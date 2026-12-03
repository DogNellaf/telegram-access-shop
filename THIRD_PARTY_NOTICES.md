# Tabler

The interface uses the real card, button, badge, table and navigation components
from [Tabler](https://github.com/tabler/tabler), package `@tabler/core` **1.7.5**.
The unmodified CSS is vendored in `shop/static/shop/vendor/tabler.min.css`.
Its MIT license is included as `shop/static/shop/vendor/TABLER-LICENSE`.
Upstream asset: https://cdn.jsdelivr.net/npm/@tabler/core@1.7.5/dist/css/tabler.min.css

The standalone browser demo contacts no CDN. The Telegram Mini App loads the
official SDK from https://telegram.org/js/telegram-web-app.js.
Product descriptions and downloadable example templates are fictional fixtures.

# Fira fonts

The Mini App uses Fira Sans (400/600). Fira Sans Extra Condensed (600) is also
vendored for brand assets as WOFF2 subsets in `shop/static/shop/fonts/`.
Both are distributed under SIL Open Font
License 1.1; the full licenses are retained beside the font files.
Upstream: https://github.com/google/fonts/tree/main/ofl/firasans and
https://github.com/google/fonts/tree/main/ofl/firasansextracondensed.

# Demonstration course

The three course covers were created with built-in ImageGen for this project.
They depict fictional teaching setups: a cup by a window, a blue perfume bottle
filmed with a phone, and a canvas pencil case beside its listing on a tablet.
Lesson layouts, diagrams, captions and text were authored for the demo. The
short MP4 clips were encoded with FFmpeg during asset preparation; no FFmpeg
binary is shipped with the application.

# Start Bootstrap Shop Item

The course storefront adapts the product overview, Bootstrap grid, navbar,
cards and checkout styling of [Start Bootstrap Shop Item](https://github.com/StartBootstrap/startbootstrap-shop-item).
Upstream revision: `7eee6160f7960c64d91431deeec7cac2457e689f`. The complete unmodified Bootstrap 5.2.3 CSS
is retained as `shop/static/shop/vendor/shop-item.css`; no CDN or Bootstrap
JavaScript is required. The source layout reference and MIT license are kept
beside it as `SHOP-ITEM-UPSTREAM.html` and `SHOP-ITEM-LICENSE`.
The original course imagery, content and access controls are this project's.
