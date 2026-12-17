"""Compile instrumentation against a clean, already built picoquic checkout."""
import argparse
import subprocess as sp
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("root", type=Path)
ap.add_argument("out", type=Path)
profile = ap.add_mutually_exclusive_group()
profile.add_argument("--large", action="store_true", help="125 kB per stream, fourfold air capacity")
profile.add_argument("--random-sizes", action="store_true", help="random split of 500 kB, fourfold air capacity")
args = ap.parse_args()
defines = ["-DLARGE_STUDY"] if args.large or args.random_sizes else []
if args.random_sizes:
    defines.append("-DRANDOM_SIZES")
root, out = args.root.resolve(), args.out.resolve()
here = Path(__file__).resolve().parent
pin = "37bb5d28aaea417649a6d4facc15f54de7d55829"
assert sp.check_output(["git", "-C", root, "rev-parse", "HEAD"], text=True).strip() == pin
sp.run(["git", "-C", root, "diff", "--exit-code", "HEAD", "--", "picoquic"], check=True)
out.mkdir(parents=True, exist_ok=True)
lib = root / "build"
src = root / "picoquic"
tls = lib / "_deps/picotls-build"


def patch(name, edits):
    data = (src / name).read_text()
    for old, new in edits:
        assert data.count(old) == 1, old
        data = data.replace(old, new)
    (out / name).write_text(data)


# Keep the native eligible list, flow control, priorities and retransmit logic.
anchor = "                found_stream = stream;\n                break;"
patch("streams.c", [(anchor, """                extern int rank_stream(picoquic_cnx_t*, picoquic_stream_head_t*, picoquic_stream_head_t*);
                int choice = rank_stream(cnx, stream, found_stream);
                if (choice) found_stream = stream;
                if (choice == 2) break;""")])
# Count unique out-of-order bytes after successful STREAM input, before the next packet.
anchor = "            bytes += data_length;\n        }\n    }\n\n    return bytes;\n}\n\n/* Shared by every frame"
patch("frames.c", [(anchor, """            extern void observe_rx(picoquic_cnx_t*, uint64_t, uint64_t, size_t);
            observe_rx(cnx, stream_id, offset, data_length);
""" + anchor)])
sp.run(["cc", "-O3", "-std=gnu11", "-Wall", "-Wextra", *defines, "-I", src,
        "-I", lib / "_deps/picotls-src/include", here / "sim.c",
        out / "streams.c", out / "frames.c", lib / "libpicoquic-core.a",
        *[tls / f"libpicotls-{x}.a" for x in ("openssl", "minicrypto", "core")],
        "-lssl", "-lcrypto", "-lpthread", "-lm", "-o", out / "sim"], check=True)
