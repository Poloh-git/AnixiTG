FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-cryptography python3-uvloop \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# alexbers/mtprotoproxy stable, MIT, 0614c35020943b2080c9bd27b5e6336270af389f
ADD --chmod=644 --checksum=sha256:3ca3847b1632534dcd04540aa037cb538a89653ae76f25d53c243921581e5002 https://raw.githubusercontent.com/alexbers/mtprotoproxy/0614c35020943b2080c9bd27b5e6336270af389f/mtprotoproxy.py /app/mtprotoproxy.py
ADD --chmod=644 --checksum=sha256:96553e3a58fd2a38f4407576ff357f7fc648593400bf6909365182680d5cb355 https://raw.githubusercontent.com/alexbers/mtprotoproxy/0614c35020943b2080c9bd27b5e6336270af389f/LICENSE /app/LICENSE.mtprotoproxy
COPY --chmod=644 config.py run.py /app/
USER 10001:10001
EXPOSE 8080
HEALTHCHECK --interval=30s --start-period=8s --timeout=4s --retries=3 CMD ["python3", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2).close()"]
CMD ["python3", "-Bu", "run.py"]
