"""yazgı-tts modelini Hugging Face önbelleğine indirir (yalnızca önbellek ıskaladığında). Anonim; 429'a karşı yeniden dener."""
import sys
import time


def main() -> int:
    from huggingface_hub import snapshot_download
    for i in range(8):
        try:
            snapshot_download("erkamk/yazgi-tts-1", allow_patterns=["config.json", "model.pt", "codec.pt", "voices/*"])
            print("model hazır")
            return 0
        except Exception as e:  # noqa: BLE001
            print(f"bekleniyor ({i + 1}/8): {type(e).__name__}")
            time.sleep(30)
    return 0  # indirilemezse render edge-tts'e düşer


if __name__ == "__main__":
    sys.exit(main())
