# Build from examples/biomni_bench (see build.sh):
#   docker buildx build --platform linux/arm64 -f metrics/Dockerfile .
#
# The Python packages are installed on the build machine, as wheels for the
# target platform, then copied onto the target image, so an arm64 image builds
# on an x86 machine without emulation.
FROM --platform=$BUILDPLATFORM ghcr.io/astral-sh/uv:0.8.22-python3.12-bookworm-slim AS packages

ARG TARGETARCH
# slow links time out with uv's default of 30 s
ENV UV_HTTP_TIMEOUT=300
# downloads are kept in a build cache (see the RUN below), outside the image
ENV UV_LINK_MODE=copy

COPY metrics/requirements.txt common/check_platform.py /tmp/

RUN --mount=type=cache,target=/root/.cache/uv \
    PLATFORM="$([ "$TARGETARCH" = arm64 ] && echo aarch64 || echo x86_64)-manylinux_2_28" \
    && uv pip install --target /opt/site-packages --python-version 3.12 \
        --python-platform "$PLATFORM" --only-binary :all: --no-deps -r /tmp/requirements.txt \
    && python3 /tmp/check_platform.py /opt/site-packages "$TARGETARCH"

# Harbor puts the task's tests in /tests and the files to grade in /logs.
# MedPerf gives containers only /tmp to write to, so both link there
RUN mkdir /opt/links && ln -s /tmp/tests /opt/links/tests && ln -s /tmp/logs /opt/links/logs

FROM python:3.12-slim-bookworm

COPY --link --from=packages /opt/site-packages /usr/local/lib/python3.12/site-packages
COPY --link --from=packages /opt/links/ /

ENV LANG=C.UTF-8
ENV HOME=/tmp
# As the tasks' verifier image: LiteLLM's bundled model list, not a download
ENV LITELLM_LOCAL_MODEL_COST_MAP=True
WORKDIR /tmp

COPY metrics/project /project

ENTRYPOINT ["python3", "/project/evaluate.py"]
