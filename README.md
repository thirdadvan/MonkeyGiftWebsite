# MonkeyGift

This repository contains the static front end for the MonkeyGift homepage and Shared Memory page. The images, videos, scripts and styles are included.

## Local preview

Run this command from the repository root.

```sh
python3 -m http.server 8872 --bind 127.0.0.1
```

Open the [homepage](http://127.0.0.1:8872/?lang=en) or [Shared Memory](http://127.0.0.1:8872/?lang=en#shared-memory).

The account, questionnaire, checkout preview and playable Yellow Box demo rely on routes served by the existing AWS deployment. A static preview can show the layout and videos, but those routes need the production services. The embedded demo may show its loading error when previewed locally.
