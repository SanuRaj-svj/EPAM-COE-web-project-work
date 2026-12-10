# Production Security Checklist

- [ ] Strong unique `DJANGO_SECRET_KEY`
- [ ] Production hosts explicitly configured
- [ ] PostgreSQL TLS enabled
- [ ] Supabase policy-document bucket private
- [ ] API keys transmitted by server-side integrations only
- [ ] Gemini and Supabase secrets absent from frontend and source control
- [ ] HTTPS redirect and HSTS enabled
- [ ] Secure cookie settings enabled
- [ ] File MIME, signature and size validation enabled
- [ ] API throttling configured
- [ ] Audit middleware enabled
- [ ] Human review required for uncertain clauses
- [ ] Backup retention and restore tests documented
- [ ] Container runs from a non-root account when platform policy permits
- [ ] Dependency and container images scanned in CI
