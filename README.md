# RustyRig Modems

Independent, receive-only modem workers for RustyRig, extracted from `rustyrig-fw/modems`.

Build with `make -j$(nproc) WITH_SSTV=no`; run tests with `make test`.
The upstream FT8 decoder is fetched into ignored `ext/ft8_lib` on first build; existing checkouts are preserved.
`make install DESTDIR=/path/to/stage WITH_SSTV=no` stages workers under `/usr/libexec/rustyrig/modems`.

Debian: `dpkg-buildpackage -b -us -uc`. Build **after** `rustyrig-fw`, which provides `rustyrig-dev`.

SSTV's third-party reference source does not declare redistribution rights. It is optional and deliberately excluded from Debian builds.
