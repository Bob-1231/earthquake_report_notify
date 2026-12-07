# Taiwan Earthquake Reports on LINE

Every minute, Cloud Scheduler triggers a Cloud Run service to check the latest earthquake reports from Taiwan’s Central Weather Administration (CWA). The service checks reports for both significant felt earthquakes and local felt earthquakes. When the origin time in either category differs from the time stored in Firestore, the service sends the designated recipient a summary through the LINE Messaging API. If the CWA provides a map, it appears below the summary.

## Example notification

The LINE notification below was received on December 7, 2026. It shows a magnitude 3.8 earthquake that struck Zhuoxi Township in Hualien County at 10:45:34, at a depth of 16.4 km. The CWA map marks the epicenter and shows the shaking intensity recorded at different locations.

<img src="docs/images/line-earthquake-notification.jpg" width="480" alt="LINE notification for a magnitude 3.8 earthquake in Zhuoxi Township, Hualien County, with a text summary and a CWA shaking intensity map">

## How the service checks for new reports

1. Cloud Scheduler sends an HTTP request to the Cloud Run endpoint every minute using the cron schedule `* * * * *`.
2. The `earthquake_monitor` function in [main.py](main.py) reads the `quake_bot/status` document from Firestore. It fetches the latest CWA report in each category and compares its origin time (`OriginTime`) with the stored value for that category.
3. If a category has no stored time or the times differ, the service includes that report in the LINE notification. It updates the corresponding Firestore fields only after LINE accepts the push request.

| CWA report category | Dataset ID | Firestore field |
| --- | --- | --- |
| Significant felt earthquakes | `E-A0015-001` | `last_significant_id` |
| Local felt earthquakes | `E-A0016-001` | `last_small_id` |

Each check retrieves one report per category. If the CWA publishes several reports in the same category between checks, only the latest can trigger a notification. The service skips revisions when the origin time matches the stored value.

## Cloud Run configuration

The Cloud Run service identity needs read and write access to the `quake_bot/status` document in Firestore. The service reads these settings at runtime.

| Setting | Purpose |
| --- | --- |
| `CWA_API_KEY` | API key for the CWA open data service |
| `LINE_CHANNEL_ACCESS_TOKEN` | LINE Messaging API channel access token for sending push messages |
| `TARGET_USER_ID` | LINE user ID of the notification recipient |
