#include "CWDateTime.h"
#include "CWPreferences.h"
#include <sys/time.h>

namespace
{
  const uint32_t TIMEZONE_LOOKUP_RETRY_INTERVAL_MS = 60000;
}

void CWDateTime::begin(const char *timeZone, bool use24format, const char *ntpServer = NTP_SERVER, const char *posixTZ = "")
{
  Serial.printf("[Time] NTP Server: %s, Timezone: %s\n", ntpServer, timeZone);
  timezoneLookupPending = false;

  if (strlen(posixTZ) > 1) {
    // An empty value still contains a null character so not empty is a value greater than 1.
    // Set to defined Posix TZ
    Serial.printf("[Time] Using manual user POSIX TZ: %s\n", posixTZ);
    myTZ.setPosix(posixTZ);
  } else {
    ClockwiseParams *params = ClockwiseParams::getInstance();
    bool hasValidCache = (params->cachedTz == timeZone && params->cachedPosix.length() > 0);

    // 1. Immediately apply cached POSIX string if available (Zero-latency boot)
    if (hasValidCache) {
      Serial.printf("[Time] Applying cached POSIX TZ for %s: %s\n", timeZone, params->cachedPosix.c_str());
      myTZ.setPosix(params->cachedPosix.c_str());
    }

    // Reuse the last known zone before attempting any network lookup.
    bool success = false;
    for (int attempt = 1; !hasValidCache && attempt <= 3; attempt++) {
      if (myTZ.setLocation(timeZone)) {
        success = true;
        break;
      }
      Serial.printf("[Time] Timezone lookup attempt %d failed, retrying...\n", attempt);
      delay(500);
    }

    // 3. If remote lookup succeeded, save/update cache in NVS
    if (success) {
      String resolved = myTZ.getPosix();
      Serial.printf("[Time] Resolved POSIX: %s -> %s\n", timeZone, resolved.c_str());
      if (resolved.length() > 0 && (params->cachedTz != timeZone || params->cachedPosix != resolved)) {
        params->cachedTz = String(timeZone);
        params->cachedPosix = resolved;
        params->save();
        Serial.println("[Time] Saved resolved POSIX to NVS cache.");
      }
    } else {
      if (hasValidCache) {
        myTZ.setPosix(params->cachedPosix.c_str());
        Serial.println("[Time] Remote lookup failed, but cached POSIX is active. Local time is preserved!");
      } else {
        retryTimeZone = String(timeZone);
        nextTimezoneLookupMillis = millis() + TIMEZONE_LOOKUP_RETRY_INTERVAL_MS;
        timezoneLookupPending = true;
        Serial.println("[Time] WARNING: Timezone lookup failed and no cache available! Running in UTC until lookup succeeds.");
      }
    }
  }

  this->use24hFormat = use24format;
#ifdef CW_S3_PROTOTYPE
  // SNTP runs on lwIP's timers. DNS and NTP waits cannot hold the alarm loop.
  configTime(0, 0, ntpServer);
#else
  ezt::setServer(String(ntpServer));
  ezt::updateNTP();
  waitForSync(10);
#endif
  configured = true;
}

void CWDateTime::update()
{
  if (!timezoneLookupPending || WiFi.status() != WL_CONNECTED ||
      static_cast<int32_t>(millis() - nextTimezoneLookupMillis) < 0)
    return;

  nextTimezoneLookupMillis = millis() + TIMEZONE_LOOKUP_RETRY_INTERVAL_MS;
  if (!myTZ.setLocation(retryTimeZone)) {
    Serial.printf("[Time] Timezone lookup for %s failed; retrying in 60 seconds.\n", retryTimeZone.c_str());
    return;
  }

  ClockwiseParams *params = ClockwiseParams::getInstance();
  String resolved = myTZ.getPosix();
  if (resolved.length() == 0) {
    Serial.printf("[Time] Timezone lookup for %s returned an empty POSIX timezone; retrying.\n", retryTimeZone.c_str());
    return;
  }

  Serial.printf("[Time] Resolved POSIX: %s -> %s\n", retryTimeZone.c_str(), resolved.c_str());
  params->cachedTz = retryTimeZone;
  params->cachedPosix = resolved;
  params->save();
  timezoneLookupPending = false;
  Serial.println("[Time] Saved resolved POSIX to NVS cache.");
}

bool CWDateTime::hasValidSystemTime()
{
  const auto now = time(nullptr);
  return now >= 946684800 && now < 4102444800LL;
}

bool CWDateTime::hasLocalTime()
{
  if (!configured || timezoneLookupPending)
    return false;
#ifdef CW_S3_PROTOTYPE
  return hasValidSystemTime();
#else
  return ezt::timeStatus() != timeNotSet;
#endif
}

time_t CWDateTime::localTime()
{
#ifdef CW_S3_PROTOTYPE
  return myTZ.tzTime(time(nullptr), UTC_TIME);
#else
  return myTZ.now();
#endif
}

uint32_t CWDateTime::getAlarmTime(uint8_t& weekday, uint16_t& minute)
{
  if (!hasLocalTime())
    return 0;
  tmElements_t local;
  ezt::breakTime(localTime(), local);
  weekday = local.Wday;
  minute = local.Hour * 60 + local.Minute;
  return (1970UL + local.Year) * 10000 + local.Month * 100 + local.Day;
}

String CWDateTime::getFormattedTime()
{
  return hasLocalTime() ? getFormattedTime(DEFAULT_TIMEFORMAT) : String("--:--");
}

String CWDateTime::getFormattedTime(const char *format)
{
#ifdef CW_S3_PROTOTYPE
  return myTZ.dateTime(time(nullptr), UTC_TIME, format);
#else
  return myTZ.dateTime(format);
#endif
}

char *CWDateTime::getHour(const char *format)
{
  static char buffer[3] = {'\0'};
  strncpy(buffer, getFormattedTime(use24hFormat ? "H" : "h").c_str(), sizeof(buffer));
  return buffer;
}

char *CWDateTime::getMinute(const char *format)
{
  static char buffer[3] = {'\0'};
  strncpy(buffer, getFormattedTime("i").c_str(), sizeof(buffer));
  return buffer;
}

int CWDateTime::getHour()
{
  return getFormattedTime(use24hFormat ? "H" : "h").toInt();
}

int CWDateTime::getMinute()
{
  return getFormattedTime("i").toInt();
}

int CWDateTime::getSecond()
{
  return getFormattedTime("s").toInt();
}

uint32_t CWDateTime::getLocalSeconds()
{
  return localTime() % 86400UL;
}

int CWDateTime::getDay() 
{
  return getFormattedTime("d").toInt();
}
int CWDateTime::getMonth()
{
  return getFormattedTime("m").toInt();
}
int CWDateTime::getWeekday() 
{
  return getFormattedTime("w").toInt()-1;
}

long CWDateTime::getMilliseconds() 
{
#ifdef CW_S3_PROTOTYPE
  timeval instant;
  gettimeofday(&instant, nullptr);
  return instant.tv_usec / 1000;
#else
  return myTZ.ms(TIME_NOW);
#endif
}

bool CWDateTime::isAM() 
{
  return getFormattedTime("a") == "am";
}

bool CWDateTime::is24hFormat() 
{
  return this->use24hFormat;
}
