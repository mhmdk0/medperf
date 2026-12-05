# Build from examples/biomni_bench (see build.sh):
#   docker buildx build --platform linux/arm64 -f model_terminus2/Dockerfile .
#
# Everything is installed on the build machine, for the target platform, then
# copied onto the target image, so an arm64 image builds on an x86 machine
# without emulation: the Python packages as wheels for the target CPU, and tmux
# from Debian's packages for it.
FROM --platform=$BUILDPLATFORM ghcr.io/astral-sh/uv:0.8.22-python3.12-bookworm-slim AS packages

ARG TARGETARCH
# slow links time out with uv's default of 30 s
ENV UV_HTTP_TIMEOUT=300
# downloads are kept in a build cache (see the RUN below), outside the image
ENV UV_LINK_MODE=copy

COPY model_terminus2/requirements.txt model_terminus2/install_tmux.py common/check_platform.py /tmp/

RUN --mount=type=cache,target=/root/.cache/uv \
    PLATFORM="$([ "$TARGETARCH" = arm64 ] && echo aarch64 || echo x86_64)-manylinux_2_28" \
    && uv pip install --target /opt/site-packages --python-version 3.12 \
        --python-platform "$PLATFORM" --only-binary :all: --no-deps -r /tmp/requirements.txt \
    && python3 /tmp/check_platform.py /opt/site-packages "$TARGETARCH" \
    && python3 /tmp/install_tmux.py "$TARGETARCH" /opt/tmux \
    && python3 /tmp/check_platform.py /opt/tmux "$TARGETARCH"

# The task's environment works in /app, with a virtualenv in /opt/venv, and
# Harbor keeps the agent's logs in /logs. MedPerf gives containers only /tmp to
# write to, so all three link there
RUN mkdir -p /opt/links/opt && ln -s /tmp/app /opt/links/app && ln -s /tmp/logs /opt/links/logs \
    && ln -s /tmp/venv /opt/links/opt/venv

FROM python:3.12-slim-bookworm

COPY --link --from=packages /opt/site-packages /usr/local/lib/python3.12/site-packages
COPY --link --from=packages /opt/tmux/usr/ /usr/
COPY --link --from=packages /opt/links/ /

ENV LANG=C.UTF-8
ENV HOME=/tmp
# As in the task's environment image
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 MPLBACKEND=Agg
# LiteLLM would otherwise download its model list at start-up
ENV LITELLM_LOCAL_MODEL_COST_MAP=True
WORKDIR /tmp

COPY model_terminus2/project /project

ENTRYPOINT ["python3", "/project/run_agent.py"]
