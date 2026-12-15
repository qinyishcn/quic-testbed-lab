"""Compile instrumentation against a clean, already built picoquic checkout."""
import subprocess as sp
import sys
from pathlib import Path

root, out = map(lambda p: Path(p).resolve(), sys.argv[1:])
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
sp.run(["cc", "-O3", "-std=gnu11", "-Wall", "-Wextra", "-I", src,
        "-I", lib / "_deps/picotls-src/include", here / "sim.c",
        out / "streams.c", out / "frames.c", lib / "libpicoquic-core.a",
        *[tls / f"libpicotls-{x}.a" for x in ("openssl", "minicrypto", "core")],
        "-lssl", "-lcrypto", "-lpthread", "-lm", "-o", out / "sim"], check=True)
