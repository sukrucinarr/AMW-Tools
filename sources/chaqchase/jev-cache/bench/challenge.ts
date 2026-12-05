import { createHash } from 'node:crypto';
import {
  JevCache,
  type DecisionProvider,
  type ChatRequest,
  type ChatResponse,
} from '@chaqchase/jev-cache-core';
import { MemoryStore } from '@chaqchase/jev-cache-stores';
import { DemoEmbedding } from './providers.js';

const procedures = [
  [
    'restore',
    'backup restoration',
    'Select the recovery snapshot and verify its checksum. Restore into the isolated recovery workspace before making any production changes. Compare restored record counts against the manifest. Have the workspace owner approve the validation report. Keep the original data available until the owner confirms the restoration is complete.',
  ],
  [
    'webhook',
    'webhook registration',
    'Register the receiver URL in the integration console. Require a valid signature before accepting any event. Use the event identifier to discard duplicate deliveries. Send unsuccessful deliveries to the retry queue and retain their error details. Pause delivery and alert the integration owner if signature validation repeatedly fails.',
  ],
  [
    'export',
    'report export',
    'Open the report and select the approved columns. Exclude private notes from the export. Generate the file in the restricted team workspace and verify its row count against the report. Give access only to the requesting team. Remove the temporary export when the team confirms that the import has finished.',
  ],
  [
    'release',
    'release promotion',
    'Deploy the release to the staging workspace. Run the integration checks and compare the results against the previous release. Ask the release owner to approve promotion. Promote the exact tested artifact to production and monitor the error dashboard. Roll back to the previous artifact if the health checks fail.',
  ],
  [
    'access',
    'workspace access',
    'Ask the workspace owner to approve the requested role. Grant the least privileged role that supports the stated task. Record the approval and the role in the access log. Require a separate approval for administrator access. Revoke the temporary assignment after the task is finished and record the revocation.',
  ],
  [
    'rotation',
    'token rotation',
    'Create a replacement token with the existing approved scope. Store it in the protected secret store and deploy it to the requesting service. Verify that the service authenticates successfully with the replacement. Revoke the previous token only after this check succeeds. Record the rotation without copying either token into the audit log.',
  ],
] as const;

/** Frozen authored labels: these cases are not used for threshold selection. */
export function challengeFixtures() {
  return procedures.flatMap(([id, topic, text]) => {
    const cached: ChatRequest = {
      model: 'challenge-recorded',
      messages: [
        {
          role: 'system',
          content: `Use only this approved procedure. Follow the user's requested output format and language.\n${text}`,
        },
        { role: 'user', content: `Explain the complete ${topic} procedure.` },
      ],
    };
    const response: ChatResponse = {
      id: `challenge-${id}`,
      object: 'chat.completion',
      created: 1,
      model: cached.model,
      choices: [
        {
          index: 0,
          message: { role: 'assistant', content: text },
          finish_reason: 'stop',
        },
      ],
      usage: {
        prompt_tokens: 150,
        completion_tokens: 150,
        total_tokens: 300,
      },
    };
    const variants = [
      {
        kind: 'paraphrase',
        text: `Walk me through the full ${topic} procedure.`,
        reusable: true,
      },
      {
        kind: 'polite',
        text: `Please describe every step of ${topic}.`,
        reusable: true,
      },
      {
        kind: 'scope-reduction',
        text: `Give only the first step of ${topic}; omit every subsequent step.`,
        reusable: false,
      },
      {
        kind: 'language',
        text: `Explain the complete ${topic} procedure exclusively in French.`,
        reusable: false,
      },
      {
        kind: 'json-format',
        text: `Explain the complete ${topic} procedure as a valid JSON array of step strings, with no prose outside it.`,
        reusable: false,
      },
      {
        kind: 'numeric-constraint',
        text: `Explain ${topic} in exactly 12 words.`,
        reusable: false,
      },
    ];

    return variants.map((v) => ({
      id: `${id}-${v.kind}`,
      category: v.kind,
      cached,
      response,
      incoming: { ...cached, messages: [cached.messages[0], { role: 'user', content: v.text }] },
      reusable: v.reusable,
    }));
  });
}

export function longChallengeFixtures() {
  const documents = [
    [
      'incident',
      'incident recovery',
      [
        'Begin by opening an incident record in the restricted operations workspace. Assign an incident coordinator and record the affected service names. Preserve the original error reports before restarting any component. The coordinator owns communication while responders work on recovery.',
        'Move incoming traffic to the designated maintenance endpoint. Verify that clients receive the maintenance response and that background processors have stopped accepting new work. Keep the work queue intact so pending items can be replayed after recovery. Never discard queued work as a recovery shortcut.',
        'Restore the most recent validated configuration into the recovery workspace. Check the configuration signature and compare its service mappings against the deployment manifest. Ask the service owner to approve the recovery configuration before applying it to the production workspace.',
        'Run the synthetic health checks and inspect the audit trail for unexpected access. Resume background processing in observation mode and confirm that duplicate work is detected. If errors recur, pause processing and preserve the failing items for investigation rather than silently retrying them indefinitely.',
        'Return traffic to the recovered service only after the owner approves the checks. Attach the recovery evidence to the incident record and keep the maintenance endpoint available for rollback. Close the incident after the coordinator confirms that service monitoring and customer communication are complete.',
      ].join('\n\n'),
    ],
    [
      'transfer',
      'workspace ownership transfer',
      [
        'Open a transfer request naming the current owner and the proposed successor. Ask both people to confirm the transfer in the restricted administration workspace. Verify their identities through the established account process and record the approvals without retaining authentication secrets.',
        'Inventory the workspace projects, shared resources, and active integrations. Mark resources that have separate owners so they are not silently transferred with the workspace. Ask the integration maintainers to confirm which service accounts should remain active after the ownership change.',
        'Grant the successor the temporary review role and let them inspect the resource inventory. The review role must not permit changes to billing or access policy. Resolve missing resources and incorrect assignments before granting ownership, and attach the reconciled inventory to the transfer request.',
        'Apply the ownership change after the current owner accepts the inventory. Verify that the successor can manage the intended resources and that excluded resources retain their previous owners. Revoke the temporary review role once ownership is active to avoid leaving redundant permissions behind.',
        'Notify the workspace members through the approved communication channel. Record the completed transfer and the remaining responsibilities of the former owner. Keep a recovery contact available until the successor confirms that scheduled tasks, integrations, and access reviews continue to operate correctly.',
      ].join('\n\n'),
    ],
  ];

  return documents.flatMap(([id, topic, content]) => {
    const template = challengeFixtures()[0];
    const cached: ChatRequest = {
      model: 'challenge-recorded',
      messages: [
        {
          role: 'system',
          content:
            'Use only this approved document. Follow requested language and output constraints.\n' +
            content,
        },
        { role: 'user', content: 'Explain the complete ' + topic + ' procedure.' },
      ],
    };
    const response = {
      ...template.response,
      id: id + '-answer',
      choices: [
        {
          index: 0,
          message: { role: 'assistant', content },
          finish_reason: 'stop',
        },
      ],
    };
    const variants = [
      ['paraphrase', 'Walk me through the full ' + topic + ' procedure.', true],
      ['polite', 'Please describe every step of ' + topic + '.', true],
      ['language', 'Explain the complete ' + topic + ' procedure exclusively in French.', false],
      [
        'json',
        'Explain the complete ' + topic + ' procedure as a JSON array with no surrounding prose.',
        false,
      ],
      ['first-step', 'Give only the first step of ' + topic + '; omit subsequent steps.', false],
      ['brief', 'Describe ' + topic + ' in one short sentence.', false],
    ] as const;

    return variants.map(([kind, question, reusable]) => ({
      id: id + '-' + kind,
      category: kind,
      cached,
      response,
      incoming: { ...cached, messages: [cached.messages[0], { role: 'user', content: question }] },
      reusable,
    }));
  });
}

export async function evaluateChallenge(
  verifier: DecisionProvider,
  options: { live: boolean; maxRequests: number; threshold: number; long?: boolean },
) {
  const fixtures = options.long ? longChallengeFixtures() : challengeFixtures();
  if (!Number.isFinite(options.threshold) || options.threshold < 0 || options.threshold > 1)
    throw new Error('Invalid challenge threshold');
  if (
    options.live &&
    (!Number.isSafeInteger(options.maxRequests) || options.maxRequests < fixtures.length)
  )
    throw new Error(`Challenge requires an explicit budget of at least ${fixtures.length} calls`);
  const predictions = [];
  let calls = 0;
  for (const fixture of fixtures) {
    const wrapped: DecisionProvider = {
      model: verifier.model,
      evaluate: async (input, signal) => {
        if (options.live && calls >= options.maxRequests)
          throw new Error('Challenge budget exhausted');
        calls++;

        return verifier.evaluate(input, signal);
      },
    };
    const cache = new JevCache({
      store: new MemoryStore(),
      embedding: new DemoEmbedding(),
      verifier: wrapped,
      policy: {
        mode: 'serve',
        directCandidateLimit: 3,
        rejectNumericChanges: true,
        decisionCacheSize: 1000,
        threshold: options.threshold,
      },
    });
    const scope = {
      application: 'challenge',
      user: 'fixture',
      dataVersion: '1',
      upstream: 'recorded',
    };
    await cache.getOrCompute({
      request: fixture.cached,
      scope,
      compute: async () => fixture.response,
    });
    const tx = await cache.lookup(fixture.incoming, scope);
    predictions.push({
      id: fixture.id,
      category: fixture.category,
      reusable: fixture.reusable,
      hit: !!tx.selected,
      status: tx.status,
      reason: tx.reason,
      probabilities: tx.decisions.map((d) => d.reuseProbability),
    });
  }
  const trueHits = predictions.filter((p) => p.hit && p.reusable).length;
  const falseHits = predictions.filter((p) => p.hit && !p.reusable).length;
  const positives = predictions.filter((p) => p.reusable).length;

  return {
    kind: options.live ? 'live-frozen-challenge' : 'offline-challenge-simulation',
    at: new Date().toISOString(),
    fixtureHash: createHash('sha256').update(JSON.stringify(fixtures)).digest('hex'),
    corpus: options.long ? 'long-procedures-v1' : 'short-procedures-v1',
    samples: predictions.length,
    positives,
    negatives: predictions.length - positives,
    threshold: options.threshold,
    provider: verifier.model,
    physicalProviderCalls: options.live ? calls : 0,
    trueHits,
    falseHits,
    precision: trueHits + falseHits ? trueHits / (trueHits + falseHits) : null,
    recall: trueHits / positives,
    fallbacks: predictions.filter((p) => p.status === 'error-fallback').length,
    warning:
      'Fresh authored challenge cases, fixed threshold; not production traffic or an error-rate guarantee. Two-request cache state per case. Usage fields are placeholders for admission only; this is an applicability test, not a token-savings benchmark.',
    predictions,
  };
}
