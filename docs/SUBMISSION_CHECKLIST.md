# Submission checklist

## Checked on the development machine

- [x] All five endpoints return the documented schemas (`scripts.api_check`)
- [x] `/v1/context` is idempotent, and a higher version replaces the old one
- [x] `/v1/tick` and `/v1/reply` answer far inside the 30-second limit
- [x] Supplied simulator's warmup, auto-reply, intent and hostile scenarios pass
- [x] No Groq key is needed at run time, so no quota can run out mid-test
- [x] Full 25-message judge run: 79.6% (85% target not met), see [EVALUATION.md](../reports/EVALUATION.md)

## Do before submitting

- [ ] Deploy to Render ([steps](DEVELOPMENT.md#5-deployment))
- [ ] `python -B -m scripts.api_check https://YOUR-URL --yes` passes on the public address
- [ ] `/v1/metadata` shows the right name and email
- [ ] An uptime monitor opens `/v1/healthz` every 5 minutes
- [ ] On the [challenge page](https://magicpin.com/vera/ai-challenge/), choose **Submit entry** and give name, email, phone and the base URL (LinkedIn is optional)
- [ ] Do not redeploy or restart until the result arrives
