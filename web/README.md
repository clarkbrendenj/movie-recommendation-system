# Midnight Theater web app

The interface and serving layer for Midnight Theater: React, TypeScript, a
Next.js App Router code structure built with vinext/Vite, Cloudflare Workers,
and Cloudflare D1. Sparse JavaScript inference serves the included movie and
whole-series models without a Python service or LLM API.

**[Open Midnight Theater](https://midnight-theater.clarkbrendenj.workers.dev)**
— Cloudflare Access sign-in required.

[Project overview](../README.md) | [App behavior and data](../docs/app-guide.md) |
[Research](../docs/experiments.md) | [Deployment](INDEPENDENT-HOSTING.md)

## Local development

Install **Node.js 22.13 or later** and ensure `node` and `npm` are on your PATH.
Run the following from `web/`:

```powershell
npm ci --include=dev --include=optional
npm run build
npm run db:migrate
npm run dev
```

The preview opens at **http://127.0.0.1:5173**. Create a local Midnight Theater
account to try ratings and lists. Local D1 state is ignored under `.wrangler/`
and is separate from hosted data. The database command applies pending local
migrations, including the separate Favorite/Watched state migration.

No API key is needed. Optional TMDB credentials are only needed for additional
posters and metadata. The development host's mock identity does not replace
the app's account sign-in.

The repository's VS Code tasks use the project-relative `web/` directory and
your installed Node runtime. They do not depend on a developer's absolute path
or an untracked portable Node download.

## Verify changes

```powershell
npm test
npm run typecheck
npm run lint
npm run build
```

The build also verifies the original curtain image, fonts, font licenses, and
favicon against [design-assets.json](design-assets.json), and checks that the
restored styles reference those assets.

With the local preview running, exercise accounts, ratings, watched state,
lists, friendship consent, and recommendations:

```powershell
node scripts/app-smoke.mjs
```

The smoke suite accepts only loopback targets and creates disposable
`local_test_*` accounts. It leaves existing users' ratings alone. Compatibility
scripts `api-smoke.mjs` and `api-tv-smoke.mjs` delegate to that suite.

## Recommendation models

| | Movies | Whole TV series |
| --- | --- | --- |
| Data | MovieLens, CMU plot text, IMDb | FilmAffinity |
| Scoring | CF + plots + cast + vote-aware IMDb prior | CF + synopsis + genres + cast + quality; 25% personal / 75% popularity |
| Available candidates | 6,818 films after exact-ID unit filtering | 1,715 series after confirmed season exclusions |
| Recorded validation Recall@10 | 0.122573 on 594 users | 0.156498 historical shared-history benchmark; 0.155084 with app-compatible series-only input, on 972 users |
| Assets | [`public/model/`](public/model/) | [`public/tv-model/`](public/tv-model/) |

These are different dataset benchmarks. The movie result belongs to the
original 6,885-candidate evaluation before the film-only serving filter; it is
not a new score for the filtered catalog or Favorite overrides. EASE scored
0.122476 on the movie cohort, effectively tying the hybrid. The TV policy is
primarily popularity, with a modest personal adjustment.

[Notebook 20](../notebooks/20_tv_model_upgrades.ipynb) tests EASE, a learned
blend, and CF normalization alternatives using the same TV cohort. It provides
validation findings and coverage diagnostics; it does not replace the app's
model assets. See the [new comparisons](../docs/experiments.md#tv-model-upgrades-notebook-20).

[Notebook 21](../notebooks/21_final_model_evaluation.ipynb) then evaluates frozen
decisions on reserved feedback. EASE scores 0.066070 versus the app movie
hybrid's 0.058387 on 592 MovieLens users. The TV candidate scores 0.106082 versus
the app policy's 0.106626 on 1,140 FilmAffinity users, so its validation gain
does not carry through. MovieLens test was previously disclosed in notebook 07;
these are separate dataset comparisons with fixed training profiles, not live
account accuracy claims. See the [final evaluation](../docs/experiments.md#final-frozen-evaluation-notebook-21).

Ratings of **8/10 or higher**, plus explicit Favorites at any score, form the
positive profile. Low ratings exclude a title but do not add a negative vector.
Rated, watched, and favorited titles are excluded from personal picks. Together
lists combine participants' complete rank percentiles and exclude their union
of seen titles without exposing anyone else's ratings. Neither rating a title
nor saving a Favorite retrains the global model.

MovieLens and FilmAffinity IDs have separate namespaces. TV personalization
uses recognized series ratings; cross-source title matching is not guessed.
See [model provenance and limits](../docs/app-guide.md#model-and-data).

Recommendation reasons name the liked or favorited title with the largest
contribution through the model's weighted signals. Quality and popularity are
described separately, and no-overlap picks use a general explanation. This
attribution does not change ranking scores or ordering.

## Project layout

| Path | Purpose |
| --- | --- |
| `app/` | Screens, layout, and user-scoped API routes |
| `components/` | App interface components |
| `lib/` | Inference, account primitives, catalog policies, and tests |
| `db/` and `drizzle/` | Database schema and append-only migrations |
| `public/model/`, `public/tv-model/` | Versioned sparse feature arrays and reference cases |
| `public/catalog/` | Display metadata and exact-identity catalog overlays |
| `scripts/` | Build, local checks, hosting preparation, and metadata helpers |

The `ASSETS` binding loads the model files; `DB` stores accounts and activity.
Bindings are declared in [hosting.json](.openai/hosting.json) and
[vite.config.ts](vite.config.ts).

## Metadata and hosting

The [app guide](../docs/app-guide.md#display-metadata-and-artwork) covers TVmaze
attribution, artwork fallbacks, optional TMDB setup, and bounded metadata
exports. Provider community scores are hidden while rating titles. Display
enrichment does not retrain the recommendation models.

[Deploy on Cloudflare](INDEPENDENT-HOSTING.md) to run the full app and D1 APIs.
The `midnight-theater` Worker retains the existing `afterglow-db` database,
account data, secret bindings, and Cloudflare Access policy. Users moving from
the previous hostname need to sign in again; their accounts and ratings remain
available. Any older private Sites deployment remains separate. Credentials
and runtime state belong outside Git.
