# rails-security — detalle adicional

## Dependency Scanning

Run these when the lockfile changes, and in CI:

```bash
bundle exec bundle-audit check --update
bundle exec brakeman --no-progress
```

Brakeman flags the patterns above statically. Treat new warnings as blocking, and record
deliberate exceptions in `config/brakeman.ignore` with a reason rather than lowering the
confidence threshold.

## Verification Checklist

- [ ] `force_ssl` and `config.hosts` set in production
- [ ] Sensitive parameters filtered from logs
- [ ] Sessions rotated on sign-in and privilege change
- [ ] Every record lookup scoped to the current user or checked by a policy
- [ ] No permit list contains a role, ownership, or account column
- [ ] No raw SQL string interpolation; `order` and `pluck` inputs allowlisted
- [ ] Every `html_safe` and `raw` reviewed
- [ ] CSRF exemptions scoped to specific actions with another auth mechanism
- [ ] Uploads validated against stored bytes, not `blob.content_type`, and fail closed when the object is unavailable
- [ ] Auth endpoints rate-limited; webhook signatures compared in constant time
- [ ] No secrets in version control; master key excluded
- [ ] `bundle-audit` and `brakeman` clean

## Related Skills

- `rails-patterns` — the architectural patterns these controls sit inside
- `security-review` — secure-by-default review patterns across languages
- Ruby security rules (`rules/ruby/security.md`, installed as `rules/ecc/ruby/security.md`)
  — the decisions and when-to-use guidance this skill implements