FROM postgres:18-bookworm

RUN sed -i 's|deb.debian.org|mirrors.xtom.jp|g' /etc/apt/sources.list.d/debian.sources \
    && echo 'Acquire::Retries "5";' > /etc/apt/apt.conf.d/80retries

RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential git cmake ca-certificates curl wget bzip2 autoconf automake libtool \
      postgresql-server-dev-18 lsb-release gnupg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build

RUN (git clone --depth 1 https://github.com/pgbigm/pg_bigm.git \
      && cd pg_bigm && make USE_PGXS=1 && make USE_PGXS=1 install \
      && echo "pg_bigm ok" >> /ext-status) || echo "pg_bigm FAILED" >> /ext-status

RUN (wget -q http://www.xunsearch.com/scws/down/scws-1.2.3.tar.bz2 \
      && tar xjf scws-1.2.3.tar.bz2 && cd scws-1.2.3 \
      && ./configure --prefix=/usr/local && make && make install \
      && cd /build && git clone --depth 1 https://github.com/amutu/zhparser.git \
      && cd zhparser && SCWS_HOME=/usr/local make && make install \
      && echo "zhparser ok" >> /ext-status) || echo "zhparser FAILED" >> /ext-status

RUN (git clone --depth 1 --recursive https://github.com/jaiminpan/pg_jieba.git \
      && cd pg_jieba && mkdir build && cd build \
      && cmake -DPostgreSQL_TYPE_INCLUDE_DIR=/usr/include/postgresql/18/server .. \
      && make && make install \
      && echo "pg_jieba ok" >> /ext-status) || echo "pg_jieba FAILED" >> /ext-status

RUN (wget -q https://packages.groonga.org/debian/groonga-apt-source-latest-bookworm.deb \
      && apt-get update && apt-get install -y ./groonga-apt-source-latest-bookworm.deb \
      && apt-get update && apt-get install -y postgresql-18-pgdg-pgroonga \
      && echo "pgroonga ok" >> /ext-status) || echo "pgroonga FAILED" >> /ext-status

RUN cat /ext-status
