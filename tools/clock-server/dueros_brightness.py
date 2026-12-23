"""Translate DuerOS brightness directives into verified Clockwise actions."""

import hmac
import time


DISCOVERY = "DuerOS.ConnectedHome.Discovery"
CONTROL = "DuerOS.ConnectedHome.Control"
DISPLAY = "clockwise-display"


def handle_directive(request, access_token, set_brightness):
    """Handle a decoded DuerOS request after the adapter has loaded its token."""
    if not isinstance(request, dict):
        raise ValueError("Invalid DuerOS request")
    header, payload = request.get("header"), request.get("payload")
    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise ValueError("Invalid DuerOS envelope")
    namespace, name = header.get("namespace"), header.get("name")
    message_id = header.get("messageId")
    if (header.get("payloadVersion") != "1" or not isinstance(message_id, str)
            or not 1 <= len(message_id) <= 128):
        raise ValueError("Invalid DuerOS header")

    def reply(name, payload, namespace=CONTROL):
        return {"header": {"namespace": namespace, "name": name, "messageId": message_id,
                           "payloadVersion": "1"}, "payload": payload}

    supplied = payload.get("accessToken")
    if (not isinstance(access_token, str) or not access_token
            or not isinstance(supplied, str) or not hmac.compare_digest(supplied.encode(), access_token.encode())):
        if namespace == DISCOVERY:
            raise PermissionError("Invalid DuerOS access token")
        return reply("InvalidAccessTokenError", {})

    if (namespace, name) == (DISCOVERY, "DiscoverAppliancesRequest"):
        display = {"applianceId": DISPLAY, "friendlyName": "时钟屏幕",
                   "friendlyDescription": "Clockwise 时钟的屏幕亮度",
                   "manufacturerName": "Clockwise", "modelName": "RGB Matrix", "version": "1",
                   "applianceTypes": ["LIGHT"], "actions": ["setBrightnessPercentage"],
                   "isReachable": True, "additionalApplianceDetails": {}}
        return reply("DiscoverAppliancesResponse",
                     {"discoveredAppliances": [display], "discoveredGroups": []}, DISCOVERY)

    if (namespace, name) != (CONTROL, "SetBrightnessPercentageRequest"):
        return reply("UnsupportedOperationError", {})
    appliance = payload.get("appliance")
    if not isinstance(appliance, dict) or appliance.get("applianceId") != DISPLAY:
        return reply("UnsupportedTargetError", {})
    brightness = payload.get("brightness")
    value = brightness.get("value") if isinstance(brightness, dict) else None
    if type(value) not in (int, float) or not 0 <= value <= 100:
        return reply("ValueOutOfRangeError", {"minimumValue": 0.0, "maximumValue": 100.0})
    result = set_brightness(int(value + 0.5))
    if result.get("ok") is not True or result.get("applied") is not True:
        return reply("UnableToSetValueError", {})
    return reply("SetBrightnessPercentageConfirmation", {"attributes": [
        {"name": "brightness", "value": result["percent"], "scale": "%",
         "timestampOfSample": int(time.time()), "uncertaintyInMilliseconds": 10,
         "legalValue": "[0, 100]"}
    ]})
