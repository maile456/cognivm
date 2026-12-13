"""Exercise the original tagged SDK in isolation on two-step corrections."""
import hashlib
import io
import itertools
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

TAG = "f84a84338664d8508a6a474a206962ea301b2c46"


def trial():
    from cognivm import CogniVM

    def state(entries, remove=False):
        vm = CogniVM()
        for n, value in enumerate(entries):
            vm.ingest("now use " + value, session_id=f"s{n}", immediate_confirm=True,
                      impact_tags=["development"])
        if remove:
            proposals = vm.propose_unlearning(entries[-1])
            report = vm.execute_unlearning(entries[-1], proposals)
            if len(report.shredded_event_ids) != 1:
                raise ValueError("expected one event")
        return [e.content for e in vm.pager.get_l2_entries()]

    for first, second in itertools.permutations(["Linux", "Windows", "macOS"], 2):
        print(json.dumps({"first": first, "second": second,
                          "before": state([first, second]),
                          "withdrawn": state([first, second], True),
                          "never_observed": state([first])}))


def run():
    from cognivm import PreferenceMemory
    tag = subprocess.check_output(["git", "rev-list", "-n1", "v1.5.0"], text=True).strip()
    if tag != TAG:
        raise ValueError("unexpected tag commit")
    archive = subprocess.check_output(["git", "archive", "--format=zip", TAG, "cognivm"])
    with tempfile.TemporaryDirectory() as temp:
        target = Path(temp) / "cognivm"
        target.mkdir()
        digest = hashlib.sha256()
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            for name in sorted(z.namelist()):
                if Path(name).parent.as_posix() == "cognivm" and name.endswith(".py"):
                    blob = z.read(name)
                    digest.update(name.encode() + b"\0" + blob)
                    (target / Path(name).name).write_bytes(blob)
        raw = subprocess.check_output([sys.executable, "-I", str(Path(__file__).resolve()), temp],
                                      cwd=temp, text=True)
    for line in raw.splitlines():
        row = json.loads(line)
        memory = PreferenceMemory([("s0", "OS", "now use " + row["first"]),
                                   ("s1", "OS", "now use " + row["second"])])
        memory.revoke("s1")
        row.update(tag=TAG, sdk_sha256=digest.hexdigest(), new=[memory.read("OS", 1)])
        yield row


if __name__ == "__main__":
    if sys.flags.isolated and len(sys.argv) == 2:
        sys.path.insert(0, sys.argv[1])
        trial()
    else:
        for entry in run():
            print(json.dumps(entry))
