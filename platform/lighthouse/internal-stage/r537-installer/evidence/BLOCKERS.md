# R5.3.7 release blockers

- Offline tests pass for the implemented local suite, but the full work-order matrix is not complete: fault injection/SIGKILL at every journal boundary and the full browser error/mobile/cross-device matrix are not run. Therefore this candidate is not marked RELEASE_READY.
- The user's read-only server export shows one runtime preimage variant for `services/api/identity/api.py`; its exact observed hash is registered for preservation, and the installer never modifies that file. The registered 99-file manifest itself recomputes to the authoritative base digest.
- Live server preflight, real systemd/service restoration, actual production SQLite backup/restore, post-install business checks, and real repeat install are NOT RUN.
- No independent `APPROVED_CODE_RELEASE` grant is confirmed. The installer will refuse installation without one. Repository code only validates this grant; it contains no grant-creation command or API.
- Knowledge content/images were not changed because approved real recipe/media/allergen material was unavailable. Existing vendor knowledge/search contract tests pass.

Do not mark FINAL or perform production installation until the remaining offline matrix is completed and server authorization plus stage-2/3 acceptance are provided.
