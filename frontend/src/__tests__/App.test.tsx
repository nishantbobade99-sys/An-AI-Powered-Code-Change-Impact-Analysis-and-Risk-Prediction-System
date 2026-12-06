import React from 'react';
import { describe, it, expect, beforeEach, vi } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import App from '../App';
import { useAuthStore } from '../stores/authStore';
import { api } from '../services/api';

describe('ImpactIQ Frontend Workflows', () => {
  beforeEach(() => {
    useAuthStore.getState().clearAuth();
    window.history.pushState({}, '', '/');
    vi.restoreAllMocks();
  });

  it('redirects unauthenticated users to login and authenticates via API', async () => {
    const loginSpy = vi.spyOn(api, 'login').mockResolvedValue({
      access_token: 'jwt-test-token',
      token_type: 'bearer',
      expires_at: new Date().toISOString(),
      user: {
        id: 'u1',
        email: 'dev@impactiq.io',
        full_name: 'Dev Architect',
        role: 'developer',
        is_active: true,
        has_github_token: false,
        created_at: new Date().toISOString(),
      },
    });
    vi.spyOn(api, 'getDashboard').mockResolvedValue({
      total_projects: 1,
      projects_analyzed: 1,
      files_analyzed: 12,
      dependencies_discovered: 18,
      total_change_analyses: 1,
      high_risk_changes: 0,
      test_recommendations: 3,
      risk_distribution: [
        { category: 'Low', count: 1 },
        { category: 'Medium', count: 0 },
        { category: 'High', count: 0 },
        { category: 'Critical', count: 0 },
      ],
      language_distribution: [{ language: 'Python', files: 12 }],
      recent_projects: [],
      recent_changes: [],
      recent_activity: [],
    });

    render(<App />);
    expect(await screen.findByText(/Sign in to ImpactIQ/i)).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText('developer@company.com'), {
      target: { value: 'dev@impactiq.io' },
    });
    fireEvent.change(screen.getByPlaceholderText('••••••••'), {
      target: { value: 'SecretPass123!' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Sign In/i }));

    await waitFor(() => {
      expect(loginSpy).toHaveBeenCalledWith({
        email: 'dev@impactiq.io',
        password: 'SecretPass123!',
      });
    });
    expect(await screen.findByText('Engineering Overview')).toBeInTheDocument();
    expect(screen.getByText('18')).toBeInTheDocument();
  });

  it('renders New Analysis page with GitHub and ZIP upload tabs', async () => {
    useAuthStore.getState().setAuth('tok', {
      id: 'u1',
      email: 'dev@impactiq.io',
      full_name: 'Dev Architect',
      role: 'developer',
      is_active: true,
      has_github_token: false,
      created_at: new Date().toISOString(),
    });
    vi.spyOn(api, 'listProjects').mockResolvedValue([]);
    window.history.pushState({}, '', '/analyze');

    render(<App />);
    expect(await screen.findByText('Analyze Software Project')).toBeInTheDocument();
    expect(screen.getByPlaceholderText('https://github.com/owner/repository')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Upload ZIP Snapshot/i }));
    expect(await screen.findByText(/Drag & drop your project .zip archive here/i)).toBeInTheDocument();
  });

  it('renders Change Impact report with risk breakdown, impacted components, and test recommendations', async () => {
    useAuthStore.getState().setAuth('tok', {
      id: 'u1',
      email: 'dev@impactiq.io',
      full_name: 'Dev Architect',
      role: 'developer',
      is_active: true,
      has_github_token: false,
      created_at: new Date().toISOString(),
    });
    vi.spyOn(api, 'getProjectOverview').mockResolvedValue({
      project: {
        id: 'p1',
        name: 'PyCommerce',
        source_type: 'zip',
        ignored_dirs: [],
        status: 'analyzed',
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
      },
      versions: [],
      languages: [],
      frameworks: [],
      inventory: {},
      directory_tree: [],
      api_endpoints: [],
      db_models: [],
      test_summary: { total_test_files: 1, total_test_cases: 1, frameworks: ['pytest'], test_files: [] },
      warnings: [],
    });
    vi.spyOn(api, 'getProjectFiles').mockResolvedValue([]);
    vi.spyOn(api, 'listProjectChanges').mockResolvedValue([
      {
        id: 'c1',
        project_id: 'p1',
        title: 'v1 -> v2 Payment Update',
        compare_mode: 'zip_snapshots',
        impacted_count: 2,
        risk_score: 64.5,
        risk_category: 'high',
        created_at: new Date().toISOString(),
      },
    ]);
    vi.spyOn(api, 'getChangeDetail').mockResolvedValue({
      id: 'c1',
      project_id: 'p1',
      compare_mode: 'zip_snapshots',
      title: 'v1 -> v2 Payment Update',
      summary: { total_changed_files: 1 },
      changed_files: [
        {
          file_path: 'app/services/payment.py',
          change_type: 'modified',
          lines_added: 3,
          lines_deleted: 1,
          diff_text: '--- a/app/services/payment.py\n+++ b/app/services/payment.py\n+validate()',
        },
      ],
      changed_symbols: [],
      impacted_components: [
        {
          id: 'imp1',
          symbol_uid: 'app/api/checkout.py::function::checkout',
          component_name: 'checkout',
          file_path: 'app/api/checkout.py',
          component_type: 'function',
          impact_level: 'direct',
          impact_category: 'api_impact',
          distance: 1,
          direction: 'upstream_caller',
          relationship_type: 'CALLS',
          dependency_path: ['payment', 'checkout'],
          criticality: 'high',
          confidence: 'confirmed',
          evidence: 'checkout calls process_payment',
          explanation: 'Potentially affected direct caller.',
        },
      ],
      risk_assessment: {
        id: 'ra1',
        overall_score: 64.5,
        risk_category: 'high',
        thresholds: { medium: 30, high: 60, critical: 80 },
        weights: { dependency_impact: 0.3 },
        summary: 'Deterministic risk score 64.5/100 (HIGH).',
        recommended_actions: ['Run recommended tests before merging.'],
        model_type: 'deterministic_baseline_v1',
        facts_vs_heuristics: {
          measured_facts: ['1 changed file'],
          heuristic_estimates: ['Criticality tiering'],
          ai_interpretations: ['Deterministic baseline active'],
        },
        factors: [
          {
            factor_key: 'dependency_impact',
            factor_name: 'Dependency Blast Radius & Depth',
            raw_value: 2,
            normalized_score: 50,
            weight: 0.3,
            weighted_contribution: 15,
            basis: 'measured_fact',
            explanation: '2 components impacted.',
          },
        ],
      },
      test_recommendations: [
        {
          id: 't1',
          test_file_path: 'tests/test_payment.py',
          test_name: 'test_process_payment',
          framework: 'pytest',
          priority: 'critical',
          rank_score: 95,
          mapping_type: 'confirmed',
          reason: 'Directly covers modified function.',
          related_components: ['process_payment'],
          expected_purpose: 'Prevent regression.',
          is_ai_suggested: false,
        },
      ],
      coverage_gaps: [],
      created_at: new Date().toISOString(),
    });

    window.history.pushState({}, '', '/projects/p1/impact?changeId=c1');
    render(<App />);

    expect(await screen.findByText('v1 -> v2 Payment Update')).toBeInTheDocument();
    expect(screen.getByText('64.5')).toBeInTheDocument();
    expect(screen.getByText('checkout')).toBeInTheDocument();
    expect(screen.getByText('test_process_payment')).toBeInTheDocument();
  });
});
