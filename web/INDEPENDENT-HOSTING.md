# Deploy Midnight Theater on Cloudflare

A Cloudflare Worker serves the full app, model assets, and APIs. D1 stores
accounts, ratings, friends, and lists. Friends use Midnight Theater accounts;
no ChatGPT sign-in or OpenAI API key is required. GitHub Pages cannot run the
server and database APIs.

[Local setup](README.md) | [Project overview](../README.md)

## Existing deployment

[Open Midnight Theater](https://midnight-theater.clarkbrendenj.workers.dev).
The existing Cloudflare Access sign-in gate and policy remain in place.

The existing Worker was renamed to `midnight-theater`, preserving its secret
bindings and **the same `afterglow-db` database UUID and `DB` binding**. The
database retains its original infrastructure name; app accounts, ratings, and
lists remain in the same database. Users visiting the new hostname need to
sign in again.

For later updates, reuse the existing Cloudflare account ID and database UUID:

```powershell
npm run build
npm run hosting:prepare -- --database-id YOUR_EXISTING_D1_DATABASE_UUID --account-id YOUR_CLOUDFLARE_ACCOUNT_ID --name midnight-theater --database-name afterglow-db
node node_modules/wrangler/bin/wrangler.js deploy --dry-run --config .independent/wrangler.json
node node_modules/wrangler/bin/wrangler.js d1 migrations apply DB --remote --config .independent/wrangler.json
node node_modules/wrangler/bin/wrangler.js deploy --config .independent/wrangler.json
```

Run these from `web/` after authenticating with Wrangler. The final two commands
apply pending migrations to the existing database and publish the app. Rebuild
and regenerate `.independent/wrangler.json` with the names above before each
deployment so the Worker, assets, and database bindings match the current
source. Verify the deployed app through its existing access gate afterward.

## First deployment to your own account

Install Node.js 22.13+ and run from `web/`:

```powershell
npm ci --include=dev --include=optional
npm test
npm run typecheck
npm run build
node node_modules/wrangler/bin/wrangler.js login
node node_modules/wrangler/bin/wrangler.js whoami
node node_modules/wrangler/bin/wrangler.js d1 create midnight-theater-db
```

Create the database only once. Use the returned database UUID and your
Cloudflare account ID below:

```powershell
npm run hosting:prepare -- --database-id YOUR_D1_DATABASE_UUID --account-id YOUR_CLOUDFLARE_ACCOUNT_ID --name midnight-theater --database-name midnight-theater-db
node node_modules/wrangler/bin/wrangler.js deploy --dry-run --config .independent/wrangler.json
node node_modules/wrangler/bin/wrangler.js d1 migrations apply DB --remote --config .independent/wrangler.json
node node_modules/wrangler/bin/wrangler.js deploy --config .independent/wrangler.json
```

The preparation command generates ignored `.independent/wrangler.json`. It
does not sign in, create cloud resources, or publish. The dry run verifies the
bundle. The final two commands apply pending migrations and deploy; use the
HTTPS URL Wrangler prints. Keep the same database UUID for future deployments.

## Manual deployments from GitHub

The [Deploy Midnight Theater workflow](https://github.com/clarkbrendenj/movie-recommendation-system/actions/workflows/deploy-midnight-theater.yml)
runs only when started manually on `main`. It targets the `midnight-theater`
Worker and the existing `afterglow-db` database. A source push runs checks
without publishing.
To use it for a different deployment, set the intended Worker/database names
in the workflow's hosting preparation step before running it.

1. Create a [Cloudflare API token](https://developers.cloudflare.com/workers/ci-cd/external-cicd/github-actions/#api-token)
   with the **Edit Cloudflare Workers** template, scoped to your hosting account,
   plus **Account / D1 / Edit** for migrations. See the
   [available token permissions](https://developers.cloudflare.com/fundamentals/api/reference/permissions/).
2. In the repository's [Actions secrets](https://github.com/clarkbrendenj/movie-recommendation-system/settings/secrets/actions),
   add `CLOUDFLARE_API_TOKEN`. Local Wrangler OAuth sign-in does not configure
   this secret.
3. In [Actions variables](https://github.com/clarkbrendenj/movie-recommendation-system/settings/variables/actions),
   add `CLOUDFLARE_ACCOUNT_ID` and `CF_D1_DATABASE_ID` for the intended account
   and existing database.
4. Open **Actions > Deploy Midnight Theater > Run workflow**, select `main`,
   and inspect the logs for the resulting URL.

The workflow installs locked dependencies, runs JavaScript tests, checks
TypeScript, and builds before applying migrations and deploying. Failed checks
prevent deployment. Runs are serialized so one deployment does not cancel
another already in progress. The GitHub token has read-only source permission;
the Cloudflare token is supplied only to settings validation and cloud commands.
A separate GitHub `production` environment is not required.

## Accounts and data

A new D1 database starts empty. Users register their own Midnight Theater
accounts, exchange friend codes, and accept a request before joining a Together
list. Email verification and automated password recovery are not included.

Any older private Sites deployment retains its separate database and access
policy. Moving its ratings requires an owner-verified import and explicit
account mappings; matching display names do not establish ownership. Legacy
platform-identity rows are not automatically claimed by new accounts.

Append schema changes as migrations. Rebuild and regenerate the deployment
config before publishing so code, assets, and schema match. Keep credentials,
local database files, and runtime state out of Git.
