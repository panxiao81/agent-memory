FROM postgres:18-bookworm

RUN sed -i 's|deb.debian.org|mirrors.xtom.jp|g' /etc/apt/sources.list.d/debian.sources \
    && echo 'Acquire::Retries "5";' > /etc/apt/apt.conf.d/80retries

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates wget postgresql-18-pgvector \
    && wget -q --tries=5 https://packages.groonga.org/debian/groonga-apt-source-latest-bookworm.deb \
    && apt-get install -y ./groonga-apt-source-latest-bookworm.deb \
    && apt-get update \
    && apt-get install -y --no-install-recommends postgresql-18-pgdg-pgroonga \
    && rm -f groonga-apt-source-latest-bookworm.deb \
    && rm -rf /var/lib/apt/lists/*
