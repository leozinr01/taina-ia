# Transcricao de audio em texto (STT) 100% local, via faster-whisper.
# O modelo Whisper baixa sozinho na 1a vez e fica em cache. Nada de audio sai da maquina.
#
# Modelo controlavel por env TAI_WHISPER_MODEL (padrao "small").
# Em CPU usamos int8 (rapido e leve); com GPU, troque para device="cuda"/compute_type="float16".

import os
from functools import lru_cache

MODELO = os.getenv("TAI_WHISPER_MODEL", "small")
DEVICE = os.getenv("TAI_WHISPER_DEVICE", "cpu")
COMPUTE = os.getenv("TAI_WHISPER_COMPUTE", "int8")

@lru_cache(maxsize=1)
def _modelo():
    from faster_whisper import WhisperModel
    return WhisperModel(MODELO, device=DEVICE, compute_type=COMPUTE)

def transcrever(caminho_audio, idioma="pt"):
    # vad_filter corta silencio/ruido; language fixo em pt melhora o portugues.
    segmentos, _info = _modelo().transcribe(caminho_audio, language=idioma, vad_filter=True)
    return " ".join(s.text.strip() for s in segmentos).strip()

# Teste rapido:  python -m tai.stt caminho_do_audio.wav
if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Uso: python -m tai.stt <arquivo_de_audio>"); raise SystemExit
    print(transcrever(sys.argv[1]))
