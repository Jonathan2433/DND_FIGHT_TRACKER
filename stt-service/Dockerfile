FROM python:3.12-slim

# av epingle : les versions PyAV recentes cassent faster-whisper
# (decode_audio utilise l'argument metadata_errors, retire depuis).
RUN pip install --no-cache-dir faster-whisper "av==12.3.0"

WORKDIR /work
COPY server.py /work/server.py

ENV STT_MODEL=large-v3-turbo STT_PORT=8899
EXPOSE 8899
CMD ["python", "/work/server.py"]
