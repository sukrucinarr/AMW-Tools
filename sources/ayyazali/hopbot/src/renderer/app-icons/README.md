# App icons

Logos for the apps in Connect Apps, named by the `icon` field of
`src/core/connectors/catalog.json`. The logos are trademarks of their owners and
are shown only to identify each app.

Each one is the vendor's own icon: the apple-touch, web-manifest or favicon image
from its website. There are two exceptions. Gmail, Google Calendar, Google Docs
and Google Slides use Google's product icons from gstatic.com. Adobe, Airtable,
Cloudflare, Grafana, Intercom, Sentry and Square use the brand marks from
[gilbarbara/logos](https://github.com/gilbarbara/logos) (CC0), because their
sites only offer small favicons.

Every icon is re-rendered as a 96×96 PNG with rounded corners. An app icon with
its own background fills the tile. A logo on a transparent background sits on a
white tile with padding and a hairline border, so it reads on both light and
dark themes.

To add an app, put `<name>.png` here in the same style and set `"icon": "<name>"`
on its catalog entry. Apps without an icon show their initial instead.
