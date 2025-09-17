from __future__ import annotations
import os, tempfile, os as _os

# ensure unsupported MPS ops fall back to CPU
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")


# -------- runtime config ----------
STT_BACKEND = os.getenv("STT_BACKEND", "whisper").lower()  # "whisper" or "faster"
STT_MODEL   = os.getenv("STT_MODEL", "large-v3")
STT_DEVICE  = os.getenv("STT_DEVICE", "auto")              # "auto" | "mps" | "cpu" | "cuda"
STT_COMPUTE = os.getenv("STT_COMPUTE", "int8")             # used only for faster-whisper
STT_LANG    = os.getenv("STT_LANG") or None

_model = None
_whisper_device = None

def _resolve_device_for_whisper(pref: str) -> str:
    if pref != "auto":
        return pref
    try:
        import torch
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"

def load_model():
    global _model, _whisper_device
    if _model is not None:
        return _model

    if STT_BACKEND == "whisper":
        import whisper, torch
        dev = _resolve_device_for_whisper(STT_DEVICE)
        try:
            _model = whisper.load_model(STT_MODEL, device=dev)
            _whisper_device = dev
            return _model
        except NotImplementedError as e:
            # Common on Apple MPS with sparse ops; fall back to CPU automatically
            if "SparseMPS" in str(e) or dev == "mps":
                _model = whisper.load_model(STT_MODEL, device="cpu")
                _whisper_device = "cpu"
                return _model
            raise

    # fallback backend = faster-whisper
    from faster_whisper import WhisperModel
    dev = "cpu" if STT_DEVICE == "auto" else STT_DEVICE
    _model = WhisperModel(STT_MODEL, device=dev, compute_type=STT_COMPUTE)
    return _model

def transcribe_bytes(audio_bytes: bytes, suffix: str = ".webm") -> str:
    model = load_model()
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(audio_bytes); tmp.flush()
        path = tmp.name
    try:
        if STT_BACKEND == "whisper":
            # safer default: no fp16 on MPS/CPU; only use fp16 on CUDA
            use_fp16 = (_whisper_device == "cuda")
            result = model.transcribe(path, language=STT_LANG, fp16=use_fp16)
            return (result.get("text") or "").strip()

        # faster-whisper path
        segs, _ = model.transcribe(path, beam_size=1, vad_filter=True, language=STT_LANG)
        return " ".join(s.text.strip() for s in segs).strip()
    finally:
        try: _os.remove(path)
        except: pass
