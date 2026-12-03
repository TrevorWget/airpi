import json
from dataclasses import replace

from airpi.config import default_config
from airpi.mqtt_ha import MqttBridge, discovery_payloads, state_payload


class FakeClient:
    def __init__(self):
        self.published = []
        self.will = None
        self.on_connect = None
        self.on_disconnect = None
        self.started = False

    def will_set(self, topic, payload, qos=0, retain=False):
        self.will = (topic, payload, qos, retain)

    def username_pw_set(self, username, password=None):
        self.user = (username, password)

    def reconnect_delay_set(self, **_kwargs):
        return None

    def max_queued_messages_set(self, _limit):
        return None

    def connect_async(self, host, port, keepalive=30):
        self.host = (host, port, keepalive)
        if self.on_connect:
            self.on_connect(self, None, {}, 0, None)

    def loop_start(self):
        self.started = True

    def loop_stop(self):
        self.started = False

    def disconnect(self):
        return None

    def publish(self, topic, payload, qos=0, retain=False):
        self.published.append((topic, payload, qos, retain))


def factory(_client_id):
    return FakeClient(), 2


def test_discovery_documents_the_four_sensors():
    config = replace(
        default_config(),
        mqtt=replace(default_config().mqtt, enabled=True, host="broker.local", username="ha", password="pw"),
        units=replace(default_config().units, temperature="F"),
    )
    messages = dict(discovery_payloads(config))
    co2 = messages["homeassistant/sensor/desk/co2/config"]
    temp = messages["homeassistant/sensor/desk/temperature/config"]
    humidity = messages["homeassistant/sensor/desk/humidity/config"]
    quality = messages["homeassistant/sensor/desk/air_quality/config"]
    assert co2["device_class"] == "carbon_dioxide"
    assert co2["unit_of_measurement"] == "ppm"
    assert co2["unique_id"] == "airpi_desk_co2"
    assert co2["state_topic"] == "airpi/desk/state"
    assert co2["availability_topic"] == "airpi/desk/availability"
    assert co2["payload_available"] == "online"
    assert co2["payload_not_available"] == "offline"
    assert co2["device"]["identifiers"] == ["airpi_desk"]
    assert temp["unit_of_measurement"] == "°F"
    assert temp["device_class"] == "temperature"
    assert humidity["device_class"] == "humidity"
    assert humidity["unit_of_measurement"] == "%"
    assert quality["value_template"] == "{{ value_json.air_quality }}"
    state = state_payload(co2_ppm=842, temp_c=22.0, humidity_pct=41.0, status="moderate", unit="F")
    assert state["co2"] == 842
    assert state["temperature"] == 71.6
    assert state["air_quality"] == "moderate"


def test_bridge_publishes_discovery_state_and_offline():
    config = replace(
        default_config(),
        mqtt=replace(default_config().mqtt, enabled=True, host="broker.local", username="ha", password="pw"),
    )
    bridge = MqttBridge(config, client_factory=factory)
    bridge.start()
    client = bridge._client
    assert client.started is True
    assert client.will[0] == "airpi/desk/availability"
    assert client.will[1] == "offline"
    assert client.user == ("ha", "pw")
    topics = [item[0] for item in client.published]
    assert "airpi/desk/availability" in topics
    assert "homeassistant/sensor/desk/co2/config" in topics
    online = next(item for item in client.published if item[0].endswith("/availability"))
    assert online[1] == "online"
    assert online[3] is True
    bridge.publish_reading(co2_ppm=900, temp_c=21.5, humidity_pct=40, status="moderate")
    state = json.loads(client.published[-1][1])
    assert state["co2"] == 900
    assert client.published[-1][0] == "airpi/desk/state"
    bridge.stop()
    assert client.published[-1][1] == "offline"
    assert bridge._connected is False


def test_disabled_bridge_does_not_connect():
    bridge = MqttBridge(default_config(), client_factory=factory)
    bridge.start()
    assert bridge._client is None
    bridge.publish_reading(co2_ppm=1, temp_c=1, humidity_pct=1, status="good")
