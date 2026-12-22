import type { BenchmarkReport, BenchmarkResultRow, ModelFamily } from './reportSchema';

interface ResourceSpec {
  training_seconds: number | null;
  model_size_mb: number | null;
  peak_memory_mb: number | null;
}

function makeSyntheticRow(
  model: string,
  family: ModelFamily,
  usesPopulation: boolean,
  resources: ResourceSpec,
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
  deltaAlsCiHalf: number | null = null,
  deltaVsRef: number | null = null,
  deltaRefCiHalf: number | null = null,
): BenchmarkResultRow {
  const n_labeled = Math.round(n_users * 0.92);
  const without_labels = n_users - n_labeled;
  const clamp01 = (v: number) => Number(Math.max(0, Math.min(1, v)).toFixed(4));
  const clampDelta = (v: number) => Number(Math.max(-1, Math.min(1, v)).toFixed(4));

  // Deterministic synthetic diagnostics strictly for UI development (NOT measured performance)
  const recall_at_50 = recall_at_10 !== null ? clamp01(recall_at_10 * 1.95) : null;
  const recall_at_100 = recall_at_10 !== null ? clamp01(recall_at_10 * 2.55) : null;
  const recall_at_200 = recall_at_10 !== null ? clamp01(recall_at_10 * 3.15) : null;
  const hit_rate_at_50 = hit_rate_at_10 !== null ? clamp01(hit_rate_at_10 * 1.55) : null;
  const hit_rate_at_100 = hit_rate_at_10 !== null ? clamp01(hit_rate_at_10 * 1.85) : null;
  const hit_rate_at_200 = hit_rate_at_10 !== null ? clamp01(hit_rate_at_10 * 2.1) : null;
  const oracle_ndcg_at_10_from_50 =
    ndcg_at_10 !== null ? clamp01(ndcg_at_10 + 0.085) : null;
  const oracle_ndcg_at_10_from_100 =
    ndcg_at_10 !== null ? clamp01(ndcg_at_10 + 0.132) : null;
  const oracle_ndcg_at_10_from_200 =
    ndcg_at_10 !== null ? clamp01(ndcg_at_10 + 0.174) : null;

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
    ndcg_ci_low: ndcg_at_10 !== null && ciHalfWidth !== null ? clamp01(ndcg_at_10 - ciHalfWidth) : null,
    ndcg_ci_high: ndcg_at_10 !== null && ciHalfWidth !== null ? clamp01(ndcg_at_10 + ciHalfWidth) : null,
    ndcg_delta_vs_als: deltaVsAls,
    delta_ci_low: deltaVsAls !== null && deltaAlsCiHalf !== null ? clampDelta(deltaVsAls - deltaAlsCiHalf) : null,
    delta_ci_high: deltaVsAls !== null && deltaAlsCiHalf !== null ? clampDelta(deltaVsAls + deltaAlsCiHalf) : null,
    model_family: family,
    uses_population_interactions: usesPopulation,
    training_seconds: resources.training_seconds,
    model_size_mb: resources.model_size_mb,
    peak_memory_mb: resources.peak_memory_mb,
    ndcg_delta_vs_reference: deltaVsRef,
    delta_vs_reference_ci_low:
      deltaVsRef !== null && deltaRefCiHalf !== null ? clampDelta(deltaVsRef - deltaRefCiHalf) : null,
    delta_vs_reference_ci_high:
      deltaVsRef !== null && deltaRefCiHalf !== null ? clampDelta(deltaVsRef + deltaRefCiHalf) : null,
    recall_at_50,
    recall_at_100,
    recall_at_200,
    hit_rate_at_50,
    hit_rate_at_100,
    hit_rate_at_200,
    oracle_ndcg_at_10_from_50,
    oracle_ndcg_at_10_from_100,
    oracle_ndcg_at_10_from_200,
  };
}

/**
 * Deterministic illustrative synthetic fixture strictly for Recommendation Lab 3.0 (Phase 2.3B) UI development.
 * NOT measured recommendation performance and NOT final test results.
 */
export const SYNTHETIC_DEMO_REPORT: BenchmarkReport = {
  schema_version: '1.0',
  dataset: 'Synthetic UI Demo Fixture',
  data_mode: 'synthetic',
  run_id: 'synthetic-ui-demo-v3',
  evaluation_mode: 'full_catalog',
  protocol_id: 'phase_2_3b_v1',
  evaluation_split: 'validation',
  reference_model: 'als_tuned',
  results: [
    // popularity
    makeSyntheticRow('popularity', 'popularity', true, { training_seconds: 1.4, model_size_mb: 0.8, peak_memory_mb: 120 }, 0, 200, 0.095, 0.132, 0.21, 0.06, 0.34, 1.8, 3.6, 0.018),
    makeSyntheticRow('popularity', 'popularity', true, { training_seconds: 1.4, model_size_mb: 0.8, peak_memory_mb: 120 }, 1, 200, 0.094, 0.13, 0.205, 0.06, 0.35, 1.9, 3.7, 0.018, 0.026, 0.019, 0.018, 0.02),
    makeSyntheticRow('popularity', 'popularity', true, { training_seconds: 1.4, model_size_mb: 0.8, peak_memory_mb: 120 }, 3, 200, 0.092, 0.128, 0.2, 0.07, 0.36, 1.9, 3.8, 0.018, -0.037, 0.02, -0.056, 0.021),
    makeSyntheticRow('popularity', 'popularity', true, { training_seconds: 1.4, model_size_mb: 0.8, peak_memory_mb: 120 }, 5, 200, 0.091, 0.125, 0.198, 0.07, 0.36, 2.0, 3.9, 0.017, -0.073, 0.021, -0.097, 0.022),
    makeSyntheticRow('popularity', 'popularity', true, { training_seconds: 1.4, model_size_mb: 0.8, peak_memory_mb: 120 }, 10, 200, 0.089, 0.121, 0.192, 0.07, 0.37, 2.0, 4.0, 0.017, -0.109, 0.022, -0.135, 0.023),

    // tfidf_title_genres (content, no population interactions)
    makeSyntheticRow('tfidf_title_genres', 'content', false, { training_seconds: 8.6, model_size_mb: 14.5, peak_memory_mb: 240 }, 0, 200, null, null, null, null, null, 3.5, 6.9, null),
    makeSyntheticRow('tfidf_title_genres', 'content', false, { training_seconds: 8.6, model_size_mb: 14.5, peak_memory_mb: 240 }, 1, 200, 0.094, 0.134, 0.208, 0.49, 0.62, 5.4, 10.8, 0.019, 0.026, 0.019, 0.018, 0.02),
    makeSyntheticRow('tfidf_title_genres', 'content', false, { training_seconds: 8.6, model_size_mb: 14.5, peak_memory_mb: 240 }, 3, 200, 0.136, 0.192, 0.294, 0.54, 0.6, 7.9, 15.2, 0.021, 0.007, 0.02, -0.012, 0.02),
    makeSyntheticRow('tfidf_title_genres', 'content', false, { training_seconds: 8.6, model_size_mb: 14.5, peak_memory_mb: 240 }, 5, 200, 0.158, 0.224, 0.336, 0.56, 0.59, 9.6, 18.8, 0.022, -0.006, 0.021, -0.03, 0.021),
    makeSyntheticRow('tfidf_title_genres', 'content', false, { training_seconds: 8.6, model_size_mb: 14.5, peak_memory_mb: 240 }, 10, 200, 0.176, 0.246, 0.368, 0.58, 0.57, 12.1, 23.4, 0.023, -0.022, 0.022, -0.048, 0.023),

    // semantic_embedding (content, no population interactions)
    makeSyntheticRow('semantic_embedding', 'content', false, { training_seconds: 42.0, model_size_mb: 68.2, peak_memory_mb: 610 }, 0, 200, null, null, null, null, null, 4.1, 8.2, null),
    makeSyntheticRow('semantic_embedding', 'content', false, { training_seconds: 42.0, model_size_mb: 68.2, peak_memory_mb: 610 }, 1, 200, 0.106, 0.148, 0.228, 0.52, 0.64, 6.2, 12.4, 0.02, 0.038, 0.02, 0.03, 0.021),
    makeSyntheticRow('semantic_embedding', 'content', false, { training_seconds: 42.0, model_size_mb: 68.2, peak_memory_mb: 610 }, 3, 200, 0.149, 0.208, 0.315, 0.55, 0.61, 8.8, 17.1, 0.022, 0.02, 0.021, 0.001, 0.021),
    makeSyntheticRow('semantic_embedding', 'content', false, { training_seconds: 42.0, model_size_mb: 68.2, peak_memory_mb: 610 }, 5, 200, 0.174, 0.244, 0.362, 0.57, 0.6, 10.6, 20.5, 0.023, 0.01, 0.022, -0.014, 0.022),
    makeSyntheticRow('semantic_embedding', 'content', false, { training_seconds: 42.0, model_size_mb: 68.2, peak_memory_mb: 610 }, 10, 200, 0.194, 0.271, 0.398, 0.59, 0.58, 13.4, 25.8, 0.024, -0.004, 0.023, -0.03, 0.024),

    // als (baseline collaborative)
    makeSyntheticRow('als', 'collaborative', true, { training_seconds: 26.5, model_size_mb: 24.0, peak_memory_mb: 480 }, 0, 200, null, null, null, null, null, null, null, null),
    makeSyntheticRow('als', 'collaborative', true, { training_seconds: 26.5, model_size_mb: 24.0, peak_memory_mb: 480 }, 1, 200, 0.068, 0.098, 0.152, 0.28, 0.48, 8.2, 16.5, 0.019, null, null, -0.008, 0.014),
    makeSyntheticRow('als', 'collaborative', true, { training_seconds: 26.5, model_size_mb: 24.0, peak_memory_mb: 480 }, 3, 200, 0.129, 0.184, 0.282, 0.33, 0.46, 10.4, 20.8, 0.022, null, null, -0.019, 0.015),
    makeSyntheticRow('als', 'collaborative', true, { training_seconds: 26.5, model_size_mb: 24.0, peak_memory_mb: 480 }, 5, 200, 0.164, 0.231, 0.348, 0.36, 0.45, 11.8, 24.0, 0.024, null, null, -0.024, 0.016),
    makeSyntheticRow('als', 'collaborative', true, { training_seconds: 26.5, model_size_mb: 24.0, peak_memory_mb: 480 }, 10, 200, 0.198, 0.278, 0.405, 0.4, 0.43, 14.5, 29.2, 0.025, null, null, -0.026, 0.016),

    // als_tuned (reference model!)
    makeSyntheticRow('als_tuned', 'collaborative', true, { training_seconds: 118.4, model_size_mb: 48.0, peak_memory_mb: 790 }, 0, 200, null, null, null, null, null, null, null, null),
    makeSyntheticRow('als_tuned', 'collaborative', true, { training_seconds: 118.4, model_size_mb: 48.0, peak_memory_mb: 790 }, 1, 200, 0.076, 0.109, 0.168, 0.3, 0.47, 9.1, 18.2, 0.02, 0.008, 0.014, null, null),
    makeSyntheticRow('als_tuned', 'collaborative', true, { training_seconds: 118.4, model_size_mb: 48.0, peak_memory_mb: 790 }, 3, 200, 0.148, 0.21, 0.318, 0.36, 0.45, 11.6, 23.1, 0.022, 0.019, 0.015, null, null),
    makeSyntheticRow('als_tuned', 'collaborative', true, { training_seconds: 118.4, model_size_mb: 48.0, peak_memory_mb: 790 }, 5, 200, 0.188, 0.264, 0.39, 0.39, 0.44, 13.2, 26.8, 0.024, 0.024, 0.016, null, null),
    makeSyntheticRow('als_tuned', 'collaborative', true, { training_seconds: 118.4, model_size_mb: 48.0, peak_memory_mb: 790 }, 10, 200, 0.224, 0.312, 0.446, 0.43, 0.42, 16.0, 32.5, 0.025, 0.026, 0.016, null, null),

    // recvae (neural collaborative)
    makeSyntheticRow('recvae', 'collaborative', true, { training_seconds: 264.0, model_size_mb: 112.5, peak_memory_mb: 1840 }, 0, 200, null, null, null, null, null, null, null, null),
    makeSyntheticRow('recvae', 'collaborative', true, { training_seconds: 264.0, model_size_mb: 112.5, peak_memory_mb: 1840 }, 1, 200, 0.081, 0.115, 0.178, 0.32, 0.49, 14.2, 28.4, 0.021, 0.013, 0.017, 0.005, 0.018),
    makeSyntheticRow('recvae', 'collaborative', true, { training_seconds: 264.0, model_size_mb: 112.5, peak_memory_mb: 1840 }, 3, 200, 0.155, 0.219, 0.33, 0.38, 0.47, 17.8, 34.6, 0.023, 0.026, 0.019, 0.007, 0.019),
    makeSyntheticRow('recvae', 'collaborative', true, { training_seconds: 264.0, model_size_mb: 112.5, peak_memory_mb: 1840 }, 5, 200, 0.196, 0.275, 0.404, 0.41, 0.46, 19.6, 38.2, 0.024, 0.032, 0.02, 0.008, 0.02),
    makeSyntheticRow('recvae', 'collaborative', true, { training_seconds: 264.0, model_size_mb: 112.5, peak_memory_mb: 1840 }, 10, 200, 0.233, 0.326, 0.462, 0.45, 0.44, 22.8, 44.5, 0.026, 0.035, 0.021, 0.009, 0.021),
  ],
};
