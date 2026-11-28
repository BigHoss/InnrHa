ARG BUILD_FROM
FROM $BUILD_FROM

# Pin the innrha release by tag. The add-on build context is this folder only,
# so the package is fetched from the repository rather than copied.
ARG INNRHA_REF=v2026.1.0
RUN apk add --no-cache git \
 && pip install --no-cache-dir \
    "innrha @ git+https://github.com/BigHoss/InnrHa@${INNRHA_REF}" \
 && apk del git

# Keeps ~/.config/innrha/session.json on the add-on's persistent /data volume,
# so restarts do not trigger innr's "new device logged in" emails.
ENV HOME=/data

COPY run.sh /
RUN chmod a+x /run.sh

CMD ["/run.sh"]
