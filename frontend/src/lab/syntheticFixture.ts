import type { BenchmarkReport, BenchmarkResultRow } from './reportSchema';

function makeSyntheticRow(
  model: string,
  feedback_budget: number,
  n_users: number,
  ndcg_at_10: number | null,
  recall_at_10: number | null,
  hit_rate_at_10: number | null,
  coverage_at_10: number | null,
  diversity_at_10: number | null,
  latency_p50_ms: number | null,
  latency_p95_ms: number | null,
  ciHalfWidth: number | null,
  deltaVsAls: number | null = null,
  deltaCiHalfWidth: number | null = null,
): BenchmarkResultRow {
  const n_labeled = Math.round(n_users * 0.92);
  const without_labels = n_users - n_labeled;
  const ndcg_ci_low =
    ndcg_at_10 !== null && ciHalfWidth !== null
      ? Number(Math.max(0, ndcg_at_10 - ciHalfWidth).toFixed(4))
      : null;
  const ndcg_ci_high =
    ndcg_at_10 !== null && ciHalfWidth !== null
      ? Number(Math.min(1, ndcg_at_10 + ciHalfWidth).toFixed(4))
      : null;
  const delta_ci_low =
    deltaVsAls !== null && deltaCiHalfWidth !== null
      ? Number(Math.max(-1, deltaVsAls - deltaCiHalfWidth).toFixed(4))
      : null;
  const delta_ci_high =
    deltaVsAls !== null && deltaCiHalfWidth !== null
      ? Number(Math.min(1, deltaVsAls + deltaCiHalfWidth).toFixed(4))
      : null;
  return {
    model,
    feedback_budget,
    n_users,
    n_labeled,
    without_labels,
    ndcg_at_10,
    recall_at_10,
    hit_rate_at_10,
    coverage_at_10,
    diversity_at_10,
    latency_p50_ms,
    latency_p95_ms,
    ndcg_ci_low,
    ndcg_ci_high,
    ndcg_delta_vs_als: deltaVsAls,
    delta_ci_low,
    delta_ci_high,
  };
}

/**
 * Illustrative synthetic fixture strictly for UI development & layout verification.
 * NOT measured recommendation performance.
 */
export const SYNTHETIC_DEMO_REPORT: BenchmarkReport = {
  schema_version: '1.0',
  dataset: 'Synthetic UI Demo Fixture',
  data_mode: 'synthetic',
  run_id: 'synthetic-ui-demo-v1',
  evaluation_mode: 'full_catalog',
  results: [
    // random
    makeSyntheticRow('random', 0, 200, 0.012, 0.018, 0.032, 0.88, 0.91, 1.2, 2.4, 0.008),
    makeSyntheticRow('random', 1, 200, 0.011, 0.016, 0.03, 0.87, 0.9, 1.3, 2.5, 0.008, -0.057, 0.018),
    makeSyntheticRow('random', 3, 200, 0.013, 0.019, 0.034, 0.89, 0.92, 1.2, 2.4, 0.008, -0.116, 0.021),
    makeSyntheticRow('random', 5, 200, 0.012, 0.017, 0.031, 0.88, 0.91, 1.3, 2.6, 0.008, -0.152, 0.022),
    makeSyntheticRow('random', 10, 200, 0.014, 0.02, 0.035, 0.88, 0.91, 1.3, 2.5, 0.008, -0.184, 0.024),

    // popularity
    makeSyntheticRow('popularity', 0, 200, 0.095, 0.132, 0.21, 0.06, 0.34, 1.8, 3.6, 0.018),
    makeSyntheticRow('popularity', 1, 200, 0.094, 0.13, 0.205, 0.06, 0.35, 1.9, 3.7, 0.018, 0.026, 0.019),
    makeSyntheticRow('popularity', 3, 200, 0.092, 0.128, 0.2, 0.07, 0.36, 1.9, 3.8, 0.018, -0.037, 0.02),
    makeSyntheticRow('popularity', 5, 200, 0.091, 0.125, 0.198, 0.07, 0.36, 2.0, 3.9, 0.017, -0.073, 0.021),
    makeSyntheticRow('popularity', 10, 200, 0.089, 0.121, 0.192, 0.07, 0.37, 2.0, 4.0, 0.017, -0.109, 0.022),

    // jaccard (zero-feedback intentionally null to show honest gap rendering)
    makeSyntheticRow('jaccard', 0, 200, null, null, null, null, null, 2.4, 4.8, null),
    makeSyntheticRow('jaccard', 1, 200, 0.074, 0.105, 0.165, 0.38, 0.56, 3.1, 6.2, 0.017, 0.006, 0.018),
    makeSyntheticRow('jaccard', 3, 200, 0.108, 0.152, 0.238, 0.42, 0.54, 4.2, 8.4, 0.019, -0.021, 0.019),
    makeSyntheticRow('jaccard', 5, 200, 0.124, 0.175, 0.268, 0.45, 0.53, 5.1, 10.2, 0.02, -0.04, 0.02),
    makeSyntheticRow('jaccard', 10, 200, 0.138, 0.194, 0.295, 0.47, 0.52, 6.4, 12.8, 0.021, -0.06, 0.021),

    // tfidf_genres
    makeSyntheticRow('tfidf_genres', 0, 200, null, null, null, null, null, 2.8, 5.5, null),
    makeSyntheticRow('tfidf_genres', 1, 200, 0.082, 0.116, 0.18, 0.34, 0.51, 3.8, 7.6, 0.018, 0.014, 0.018),
    makeSyntheticRow('tfidf_genres', 3, 200, 0.118, 0.166, 0.258, 0.39, 0.49, 5.2, 10.4, 0.019, -0.011, 0.019),
    makeSyntheticRow('tfidf_genres', 5, 200, 0.135, 0.191, 0.29, 0.41, 0.48, 6.8, 13.1, 0.021, -0.029, 0.02),
    makeSyntheticRow('tfidf_genres', 10, 200, 0.152, 0.212, 0.32, 0.44, 0.47, 8.5, 16.2, 0.022, -0.046, 0.021),

    // tfidf_title_genres
    makeSyntheticRow('tfidf_title_genres', 0, 200, null, null, null, null, null, 3.5, 6.9, null),
    makeSyntheticRow('tfidf_title_genres', 1, 200, 0.094, 0.134, 0.208, 0.49, 0.62, 5.4, 10.8, 0.019, 0.026, 0.019),
    makeSyntheticRow('tfidf_title_genres', 3, 200, 0.136, 0.192, 0.294, 0.54, 0.6, 7.9, 15.2, 0.021, 0.007, 0.02),
    makeSyntheticRow('tfidf_title_genres', 5, 200, 0.158, 0.224, 0.336, 0.56, 0.59, 9.6, 18.8, 0.022, -0.006, 0.021),
    makeSyntheticRow('tfidf_title_genres', 10, 200, 0.176, 0.246, 0.368, 0.58, 0.57, 12.1, 23.4, 0.023, -0.022, 0.022),

    // als (cold-start 0 intentionally null — requires visible interactions)
    makeSyntheticRow('als', 0, 200, null, null, null, null, null, null, null, null),
    makeSyntheticRow('als', 1, 200, 0.068, 0.098, 0.152, 0.28, 0.48, 8.2, 16.5, 0.019),
    makeSyntheticRow('als', 3, 200, 0.129, 0.184, 0.282, 0.33, 0.46, 10.4, 20.8, 0.022),
    makeSyntheticRow('als', 5, 200, 0.164, 0.231, 0.348, 0.36, 0.45, 11.8, 24.0, 0.024),
    makeSyntheticRow('als', 10, 200, 0.198, 0.278, 0.405, 0.4, 0.43, 14.5, 29.2, 0.025),
  ],
};
