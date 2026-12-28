FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update -qq && apt-get install -y -qq \
    build-essential \
    cmake \
    git \
    libssl-dev \
    zlib1g-dev \
    libcurl4-openssl-dev \
    openssl \
    python3 \
    python3-pytest \
    python3-websockets \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Build uSockets + uWebSockets with OpenSSL (wss://)
RUN git clone --depth 1 --branch v20.64.0 --recursive https://github.com/uNetworking/uWebSockets.git /opt/uWebSockets && \
    make -C /opt/uWebSockets/uSockets WITH_OPENSSL=1 -j$(nproc)

WORKDIR /src
COPY modules/core /src/modules/core
COPY modules/websocket /src/modules/websocket
COPY modules/examples /src/modules/examples
COPY benchmarks/asterisk/media /src/media
COPY benchmarks/websocket/ws_load_client.py /src/ws_load_client.py

RUN cmake -S /src/modules/websocket -B /src/build-ws -DCMAKE_BUILD_TYPE=Release -DUWS_DIR=/opt/uWebSockets && \
    cmake --build /src/build-ws -j$(nproc)

RUN mkdir -p /etc/gclu /tmp/gclu_ws_media && \
    sed -i 's|https://api.example.local/v1/reservations|http://mock-reservation-api:8080/v1/reservations|g' /src/modules/examples/restaurant-booking.gclu.json && \
    openssl req -x509 -newkey rsa:2048 -nodes \
      -keyout /etc/gclu/key.pem -out /etc/gclu/cert.pem \
      -days 1 -subj "/CN=websocket"

EXPOSE 8443
CMD ["/src/build-ws/gclu_ws_gateway"]
