# Release blockers

- No authorized access to the target server was available, so live preimage, database state, runtime services, and all server-side recovery tests remain unverified.
- No independent code-release approval bound to this exact package is present. The installer will refuse installation without it and will not create/modify the grant.
- Browser/device acceptance is not run. Syntax and local policy tests are not business acceptance.
- Eight of 99 exact source preimages are not present locally. The installer hashes all 99 registered server files before any write and refuses unknown drift; none of the eight is a changed payload file.
- Knowledge assets were not augmented because no approved real image/recipe/allergen source was available.

Do not mark FINAL or install until the work-order critical tests pass and release authorization is independently provisioned.


## Observed server preflight drift

The operator's read-only export confirmed `services/api/identity/api.py` differs from the registered R5.3.6 preimage (registered `1dd4a141f626dd29aec2351527a2f627852235978fe1ba84011a3d039a4c79ff`; observed `b6ecae90641f23cbfab39a97295ee209c92059461d73f416f073fb651bba65ce`). The file was recovered as an exact source export and is registered as a preserved preimage in this candidate. It is not modified by the payload. The final manifest records this hash for repeat-install verification. This does not constitute code-release authorization or installation acceptance.
