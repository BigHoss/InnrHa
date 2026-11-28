#!/usr/bin/with-contenv bashio
# Translate add-on options and the Mosquitto service into innrha settings,
# then run the MQTT bridge in the foreground.

export INNRHA_USERNAME="$(bashio::config 'innr_username')"
export INNRHA_PASSWORD="$(bashio::config 'innr_password')"
export INNRHA_REGION="$(bashio::config 'region')"

export INNRHA_MQTT_HOST="$(bashio::services mqtt 'host')"
export INNRHA_MQTT_PORT="$(bashio::services mqtt 'port')"
export INNRHA_MQTT_USERNAME="$(bashio::services mqtt 'username')"
export INNRHA_MQTT_PASSWORD="$(bashio::services mqtt 'password')"

if [ -z "${INNRHA_USERNAME}" ] || [ -z "${INNRHA_PASSWORD}" ]; then
    bashio::log.fatal "Set innr_username and innr_password in the add-on configuration."
    exit 1
fi

bashio::log.info "Starting innrha daemon (MQTT ${INNRHA_MQTT_HOST}:${INNRHA_MQTT_PORT})"
exec innrha daemon
