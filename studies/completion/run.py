"""Run the complete paired grid and store each UE's completion times and byte counts."""
import argparse
import concurrent.futures
import gzip
import itertools
import subprocess
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("picoquic", type=Path)
    ap.add_argument("binary", type=Path)
    ap.add_argument("target", type=Path)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--seeds", type=int, default=32)
    ap.add_argument("--stream-study", action="store_true",
                    help="only run the five additional stream policies with RR air service")
    args = ap.parse_args()
    cert = args.picoquic.resolve() / "certs"
    cmd = [args.binary.resolve(), cert / "cert.pem", cert / "key.pem"]
    configs = [p for p in itertools.product(range(10), range(15), range(4), range(86100,86100+args.seeds))
               if p[0] or p[2] == 0]
    if args.stream_study:
        configs = list(itertools.product(range(10),range(15,20),[0],range(86100,86100+args.seeds)))

    def run(cfg):
        result = subprocess.check_output(cmd + list(map(str, cfg)))
        if len(result.splitlines()) != (1,4,4,4,4,8,4,4,4,8)[cfg[0]]*8:
            raise ValueError(cfg)
        return result

    probes = [(3,p,0,86101) for p in range(15,20)] if args.stream_study else [
        (0,1,0,86100), (2,0,0,86101), (5,11,1,86102), (3,6,2,86103)]
    for cfg in probes:
        assert run(cfg) == run(cfg), cfg
    head = ["scenario","air","policy","seed","batch","ue","offset_us"]
    head += [f"done{j}_us" for j in range(4)]
    head += [f"{prefix}{k}_B" for prefix in ("cell","own") for k in range(5,61,5)]
    head.append("repolls")
    args.target.parent.mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        with gzip.GzipFile(filename=str(args.target), mode="wb", mtime=0, compresslevel=6) as out:
            out.write((",".join(head)+"\n").encode())
            for n, data in enumerate(pool.map(run, configs),1):
                out.write(data)
                if n % 1000 == 0 or n == len(configs):
                    print(f"{n} / {len(configs)}", flush=True)


if __name__ == "__main__":
    main()
