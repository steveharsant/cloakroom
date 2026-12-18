# Contributing

Issues and pull requests are welcome.

## Ground rules

- **Standard library only.** Cloakroom handles secrets; every dependency adds supply-chain risk.
  A PR that adds a runtime dependency needs a very strong reason.
- **No operation may return a secret value**, on any interface, ever, including debug output,
  error messages and logs.
- **Security-relevant changes need tests.** That covers redaction, the allowlist or denylist,
  environment scrubbing, and the socket and HTTP gates.
- **Use dummy values in tests.** Avoid real token prefixes (`ghp_`, `AKIA`, `xox…`) so secret
  scanners don't fire.

## Setup

```bash
git clone https://github.com/steveharsant/cloakroom.git
cd cloakroom
python3 -m unittest discover -s tests -v
```

To work on the page, run `bin/cloakroom serve` in a terminal and open it with `bin/cloakroom open`.
Edits to `cloakroom/web.py` take effect after a broker restart (`bin/cloakroom stop`).

## Reporting security issues

See [SECURITY.md](SECURITY.md). Please don't open public issues for vulnerabilities.
