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
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--stream-study", action="store_true",
                    help="only run the five additional stream policies with RR air service")
    group.add_argument("--large", action="store_true", help="all eleven stream study policies at 125 kB")
    group.add_argument("--random-sizes", action="store_true", help="paired random sizes summing to 500 kB")
    args = ap.parse_args()
    large = args.large or args.random_sizes
    cert = args.picoquic.resolve() / "certs"
    cmd = [args.binary.resolve(), cert / "cert.pem", cert / "key.pem"]
    configs = [p for p in itertools.product(range(10), range(15), range(4), range(86100,86100+args.seeds))
               if p[0] or p[2] == 0]
    if args.stream_study:
        configs = list(itertools.product(range(10),range(15,20),[0],range(86100,86100+args.seeds)))
    if large:
        modes = [0,1,5,9,6,8,15,16,17,18,19]
        configs = list(itertools.product(range(10),modes,[0],range(86100,86100+args.seeds)))
    profile = subprocess.check_output([cmd[0],"--profile"],text=True).strip()
    expected = "125000 4 30 300000 450000" if large else "10000 1 12 300000 300000"
    assert profile == expected + (" random" if args.random_sizes else ""), profile

    def run(cfg):
        result = subprocess.check_output(cmd + list(map(str, cfg)))
        if len(result.splitlines()) != (1,4,4,4,4,8,4,4,4,8)[cfg[0]]*8:
            raise ValueError(cfg)
        return result

    probes = [(3,p,0,86101) for p in range(15,20)] if args.stream_study else [
        (0,1,0,86100), (2,0,0,86101), (5,11,1,86102), (3,6,2,86103)]
    if large:
        probes = [(i,m,0,86100) for i,m in [(2,0),(3,17),(6,1),(9,16)]]
    for cfg in probes:
        assert run(cfg) == run(cfg), cfg
    head = ["scenario","air","policy","seed","batch","ue","offset_us"]
    head += [f"done{j}_us" for j in range(4)]
    head += [f"{prefix}{k}_B" for prefix in ("cell","own") for k in range(5,151 if large else 61,5)]
    if large:
        head += [f"stream{j}_50_B" for j in range(4)]
    if args.random_sizes:
        head += [f"size{j}_B" for j in range(4)]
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
