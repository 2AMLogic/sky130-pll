"""Additional waveform observations for the two-arm phase calibration probe."""
import math
from bisect import bisect_left

from . import locktiming as L


def bank_nodes(arm, tap, count):
    return [f"x{arm}.q{tap}{i}" for i in range(1, count)]


def validate(spec, window_start):
    try:
        times = [spec["sample_start_s"], spec["code_read_s"]]
        names = [spec["launch"], spec["mode"], *spec["arms"], *spec["arms"].values(),
                 *spec["clocks"].values()]
        if (set(spec["clocks"]) != {"acq", "rel"}
                or not all(isinstance(n, str) and n for n in names)
                or type(spec["taps"]) is not int or spec["taps"] < 2
                or not all(math.isfinite(t) for t in times)
                or not 0 <= times[0] < times[1] < window_start):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        raise L.LockTimingError("invalid calibration clocks, banks or readout window") from e
    arms = spec["arms"]
    if set(arms) != {"ref", "fb"} or arms["ref"].lower() == arms["fb"].lower():
        raise L.LockTimingError("calibration requires ref and fb arms on distinct inputs")


def traces(spec):
    names = {spec["launch"], spec["mode"], *spec["clocks"].values(), *spec["arms"].values()}
    for arm in spec["arms"]:
        for tap in spec["clocks"]:
            names.add(f"{arm}_{tap}")
            names.update(bank_nodes(arm, tap, spec["taps"]))
    return names


def thermometer(values, vdd):
    """Reject an unsettled Q or a bubble. Tap zero is the implicit first leaf."""
    bits = ["0" if v <= 0.2 * vdd else "1" if v >= 0.8 * vdd else "?" for v in values]
    code = "".join(bits)
    tap = None if "?" in code or "01" in code else code.count("1")
    return dict(code=code, tap=tap, saturated=None if tap is None else tap in (0, len(bits)))


def read_at(t, v, when):
    i = bisect_left(t, when)
    if i == len(t) or when < t[0]:
        raise L.LockTimingError("code read outside the saved waveform")
    if t[i] == when:
        return v[i]
    f = (when - t[i - 1]) / (t[i] - t[i - 1])
    return v[i - 1] + f * (v[i] - v[i - 1])


def observe(m, point):
    spec = m["measurement"]["calibration"]
    waves = point["waveforms"]
    missing = traces(spec) - waves.keys()
    if missing:
        raise L.LockTimingError(f"missing calibration traces: {sorted(missing)}")
    samples = {n: L.validate_waveform(waves[n], n) for n in traces(spec)}

    def edges(node, start, stop, threshold, edge="rising"):
        t, v = samples[node]
        if t[0] > start or t[-1] < stop:
            raise L.LockTimingError(f"incomplete waveform for {node}")
        return L.crossings(t, v, threshold, edge, start, stop)

    start, read = spec["sample_start_s"], spec["code_read_s"]

    def single(node, edge="rising"):
        crossings = edges(node, start, read, m["measurement"]["acq"]["threshold_v"], edge)
        if len(crossings) != 1:
            raise L.LockTimingError(f"expected one calibration edge on {node}, found {len(crossings)}")
        return crossings[0]

    launch = single(spec["launch"])
    intervals = {tap: single(clk) - launch for tap, clk in spec["clocks"].items()}
    mode_end = single(spec["mode"], "falling")
    if not 0 < intervals["acq"] < intervals["rel"] < mode_end - launch:
        raise L.LockTimingError("expected launch, acquisition, release, then mode exit")
    win = m["windows"]
    begin, end = win["window_start_s"], win["window_stop_s"]
    observations = {}
    for arm, pin in spec["arms"].items():
        for tap in spec["clocks"]:
            threshold = m["measurement"][tap]["threshold_v"]
            inputs = edges(pin, begin, end, threshold)
            if not inputs:
                raise L.LockTimingError(f"no normal rising edge on {pin}")
            out = f"{arm}_{tap}"
            outputs = edges(out, begin, end, threshold)
            # edges already includes the window stop. Only a later input cuts a pair short.
            if len(outputs) != len(inputs) or any(
                    not a <= b < c for a, b, c in zip(inputs, outputs, inputs[1:] + [math.inf])):
                raise L.LockTimingError(f"{out} has no unique rising edge per normal input")
            values = [read_at(*samples[node], read) for node in bank_nodes(arm, tap, spec["taps"])]
            code = thermometer(values, point["coord"]["vdd_v"])
            if code["tap"] is None:
                raise L.LockTimingError(f"invalid thermometer code at readout on {out}: {code['code']}")
            observations[out] = dict(**code, threshold_v=threshold,
                                     rising_widths_s=[b - a for a, b in zip(inputs, outputs)])
    return dict(intervals_s=intervals, mode_exit_s=mode_end, outputs=observations)


def reduce_row(manifest, point):
    row = L.reduce_point(manifest, point)
    if "calibration" in manifest["measurement"] and row["status"] == L.OK:
        try:
            row["calibration"] = observe(manifest, point)
        except L.LockTimingError as e:
            row = L.empty_row(row["coord"], L.MALFORMED, str(e))
    return dict(row, reason=point["reason"])


def resumed_row(measurement, row):
    """Normalize older calibration evidence in the combined result."""
    spec = measurement.get("calibration")
    if spec is None or row["status"] not in (L.OK, L.MALFORMED):
        return row
    error = row.get("error")
    if row["status"] == L.OK:
        try:
            for arm in spec["arms"]:
                for tap in spec["clocks"]:
                    out = row["calibration"]["outputs"][f"{arm}_{tap}"]
                    if not out["rising_widths_s"]:
                        raise L.LockTimingError("missing calibration rising widths in saved group")
                    # Older reducers could measure release edges at the acquisition threshold.
                    threshold = out.get("threshold_v", measurement["acq"]["threshold_v"])
                    if threshold != measurement[tap]["threshold_v"]:
                        raise L.LockTimingError("incompatible calibration rising threshold in saved group")
            return row
        except (KeyError, TypeError):
            error = "missing calibration rising widths in saved group"
        except L.LockTimingError as e:
            error = str(e)
    return dict(L.empty_row(row["coord"], L.MALFORMED, error), reason=row.get("reason"))


def grade_candidate(manifest, rows):
    """Grade both ends of each calibration width range with the shared grader."""
    spec = manifest["measurement"].get("calibration")
    if spec is None:
        return L.grade_candidate(manifest, rows)

    # The closest endpoints also test max(acq) < min(rel) across coordinates.
    # The opposite endpoints cover the acquisition floor and release ceiling.
    closest, farthest = [], []
    for row in rows:
        if row["status"] != L.OK:
            closest.append(row)
            farthest.append(row)
            continue
        outputs = row["calibration"]["outputs"]
        widths = {tap: [width for arm in spec["arms"]
                        for width in outputs[f"{arm}_{tap}"]["rising_widths_s"]]
                  for tap in ("acq", "rel")}
        closest.append(dict(row, w_acq_s=max(widths["acq"]), w_rel_s=min(widths["rel"])))
        farthest.append(dict(row, w_acq_s=min(widths["acq"]), w_rel_s=max(widths["rel"])))

    result = L.grade_candidate(manifest, closest)
    other = L.grade_candidate(manifest, farthest)
    for check, verdict in other["verdicts"].items():
        if verdict == L.MISS:
            result["verdicts"][check] = L.MISS
    if other["verdict"] == L.MISS:
        result["verdict"] = L.MISS
    return result
