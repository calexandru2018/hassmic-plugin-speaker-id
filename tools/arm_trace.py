"""Judge the ARM guest's QEMU -strace log using hassmic's own filter reader.

QEMU exposes symbolic flags and sometimes prints the buffer passed to sendto.
Decode only arguments the policy tests. Fail closed on new calls or formats.
No trace text (which can include audio and storage bytes) goes to CI logs.
"""
import re
import runpy

# make filter-check verifies the generator before this module runs.
sdk = runpy.run_path("build/mkfilter.py")
table = sdk["load"]("sdk/filter.def")
calls = {name: (nr, {i for rule in rules for i, _, _ in rule})
         for nr, name, _, rules in sdk["calls"](table, "arm")}
# musl probes the time64 ABI. filter.def's 'above' would return ENOSYS
# on the device, whereas QEMU can implement the call directly.
calls["clock_gettime64"] = (403, set())
flags = dict(sdk["CONST"], NULL=0, PROT_NONE=0, PROT_READ=1, PROT_WRITE=2)


def number(field):
    value = 0
    for part in field.strip().split("|"):
        value |= flags[part] if part in flags else int(part, 0)
    return value


def check_trace(lines):
    last = None
    for line_no, line in enumerate(lines, 1):
        m = re.fullmatch(r"(\d+) (\w+)\((.*)\)(?: = .*)?", line.rstrip())
        if not m or m[2] not in calls:
            raise ValueError(f"unrecognized ARM syscall at trace line {line_no}")
        pid, name, body = m.groups()
        nr, required = calls[name]
        # A quoted sendto buffer can itself contain commas.
        fields = body.rsplit(",", 4) if name == "sendto" else body.split(",")
        if name == "sendto":
            fields.insert(0, "")
        try:
            args = {i: number(fields[i]) for i in required}
        except (IndexError, ValueError):
            raise ValueError(f"unreadable {name} arguments at trace line {line_no}") from None
        verdict = sdk["judge"](table, "arm", nr, args, {"PID": int(pid)})
        if verdict not in ("allow", sdk["CONST"]["ENOSYS"]):
            raise ValueError(f"filter.def refused {name} at trace line {line_no}")
        last = name
    if last not in ("exit", "exit_group"):
        raise ValueError("empty or incomplete ARM syscall trace")


if __name__ == "__main__":
    end = "1 exit_group(0)"
    check_trace(["1 sendto(3,\"a,b\",3,MSG_NOSIGNAL,NULL,0) = 3",
                 "1 clock_gettime64(1,0) = 0", end])
    for bad in ["1 socket(1,2,3)", "1 mmap2(NULL,4096,PROT_EXEC,MAP_PRIVATE|MAP_ANONYMOUS,-1,0)",
                "1 sendto(3,0,1,0,1,4)", "1 sendto(3,0,1,UNKNOWN,NULL,0)", "1 tgkill(2,1,9)"]:
        try:
            check_trace([bad, end])
        except ValueError:
            continue
        raise SystemExit("forbidden call passed the ARM judge")
    print("ARM trace judge passed positive and negative controls")
