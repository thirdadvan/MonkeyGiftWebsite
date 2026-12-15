# MonkeyGift

This repository contains the static front end for the MonkeyGift homepage and Shared Memory page. The images, videos, scripts and styles are included.

## Local preview

Run this command from the repository root.

```sh
python3 -m http.server 8872 --bind 127.0.0.1
```

Open the [homepage](http://127.0.0.1:8872/?lang=en) or [Shared Memory](http://127.0.0.1:8872/?lang=en#shared-memory).

The static preview shows the layout and videos. The account, questionnaire, checkout and playable demo depend on services hosted on AWS.

## Shared Memory

Both purchase buttons and the questionnaire link open `/questionnaire/` with the selected language. Visitors sign up or sign in, return to the questionnaire, then review their answers and delivery email before checkout. They can edit their answers on the review screen.

Skipping payment saves a pending order. Redeeming a valid full-discount production voucher settles the order at £0 and sends it to the production queue. The server handles order numbers, voucher validation and fulfilment.

The Yellow Box loads from `/play/yellow-box-demo/` on the same origin. The homepage measures the game content when scenes change or the screen rotates. To check the fit, open [Shared Memory](https://www.monkeygift.net/?lang=en#shared-memory), start the demo and rotate the device. The entire scene and its controls should fit without scrolling inside the frame.
