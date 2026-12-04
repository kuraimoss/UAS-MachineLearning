"""Worker yang tetap hidup: satu permintaan JSON per baris masuk, satu balasan per baris keluar.

Masuk  : {"id": "7", "path": "/tmp/plat-123.jpg"}
Keluar : {"id": "7", "ok": true, "result": {...}}
         {"id": "7", "ok": false, "code": "NO_PLATE", "message": "Plat tidak terdeteksi"}

Dijalankan dan diawasi oleh backend-go/internal/engine.
"""

import json
import os
import signal
import sys
import time
import traceback


def main() -> int:
    # Pengelola proses mengirim Ctrl+C ke seluruh kelompok; yang berhak menghentikan
    # worker hanya server Go, dengan menutup stdin.
    signal.signal(signal.SIGINT, signal.SIG_IGN)

    # Salurkan print() dari pustaka ke stderr supaya stdout hanya berisi protokol.
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    os.dup2(2, 1)

    started = time.perf_counter()
    from plat.pipeline import Engine, PlateError

    engine = Engine(threads=int(os.getenv("ENGINE_THREADS", "2")))
    engine.warm_up()

    def send(message: dict) -> None:
        replies.write(json.dumps(message, ensure_ascii=False, separators=(",", ":")) + "\n")
        replies.flush()

    send({
        "event": "ready",
        "load_ms": round((time.perf_counter() - started) * 1000),
        "models": {
            "detector": "YOLOv8n plat Indonesia (latihan sendiri)",
            "characters": "YOLO11n karakter plat Indonesia",
            "reader": "CCT-XS dilatih ulang untuk plat Indonesia + CCT-S global",
        },
    })

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        request = json.loads(line)
        reply: dict = {"id": request.get("id", "")}
        try:
            reply.update(ok=True, result=engine.analyze(request["path"]))
        except PlateError as err:
            reply.update(ok=False, code=err.code, message=str(err))
        except Exception:
            traceback.print_exc(file=sys.stderr)
            reply.update(ok=False, code="INTERNAL_ERROR", message="Pembacaan gagal di server")
        send(reply)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
