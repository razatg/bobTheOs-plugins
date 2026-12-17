"""Creative-copy proposals: the final choices, saved for approval. They go live through bob_make_live
(apply/creative_copy.py)."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from ..platform.core import *
from ..platform.data import *
from ..google_ads import *
from ..platform.presentation import *
from .suggest import *
from .rules import validate_copy
from ..platform.handover import hand_over, table


def _merge_proposal_choices(plan: dict, choices: list[dict]) -> list[dict]:
    """Accept existing agent suggestions or complete candidate rows, retaining evidence."""
    import copy
    baseline = plan.get('changes', [])
    result = []
    editable = {'campaign_id', 'campaign_name', 'ad_group_id', 'ad_group_name', 'ad_id', 'asset_id',
                'field_type', 'current_text', 'suggested_text', 'action', 'rationale'}
    identity = ('ad_group_id', 'ad_id', 'asset_id', 'field_type')
    for choice in choices:
        if not isinstance(choice, dict):
            die('each creative choice must be an object')
        if 'id' in choice or 'text' in choice:
            if set(choice) - {'id', 'text', 'rationale'} or 'id' not in choice or 'text' not in choice:
                die('suggestions require id and text, with optional rationale')
            matches = [row for index, row in enumerate(baseline, 1)
                       if str(row.get('group_id') if plan.get('groups') else index) == str(choice['id'])]
            if not matches:
                die(f"suggestion ID {choice['id']} is absent from the candidate plan")
            for row in matches:
                item = copy.deepcopy(row)
                item.update(suggested_text=choice['text'], action='replace',
                            rationale=choice.get('rationale') or row.get('rationale') or 'Selected by the baseline performance review')
                result.append(item)
        else:
            matches = [row for row in baseline if all(str(row.get(key, '')) == str(choice.get(key, '')) for key in identity)]
            if len(matches) > 1:
                die('candidate identity is ambiguous; regenerate the candidate plan')
            base = matches[0] if matches else {}
            unexpected = set(choice) - editable - set(base)
            if unexpected:
                die('unsupported creative fields: ' + ', '.join(sorted(unexpected)))
            if base and choice.get('current_text', base['current_text']) != base['current_text']:
                die('current copy differs from the candidate evidence')
            item = copy.deepcopy(base)
            item.update(choice)
            if base:
                item.setdefault('rationale', 'Selected by the baseline performance review')
            result.append(item)
    identities = [tuple(str(row.get(key, '')) for key in identity) for row in result]
    if len(set(identities)) != len(identities):
        die('duplicate creative choices; each target may appear only once')
    for index, row in enumerate(result, 1):
        if row.get('apply_status') == 'applied':
            die('an already-applied asset cannot be proposed again')
        row['change_index'] = index
    return result


def creative_copy_propose(args: argparse.Namespace) -> None:
    """Save final asset choices without requiring an agent to hand-edit a mutation file."""
    import yaml
    profile = load_profile(required=True)
    account = str(profile['google_ads_customer_id']).replace('-', '')
    candidates = [Path(args.plan)] if args.plan else sorted((STATE_ROOT / 'creative-copy').glob('*.yaml'))
    if not candidates:
        die('there are no copy candidates yet: run suggest-creative-copy first')
    plan = yaml.safe_load(candidates[-1].read_text())
    if str(plan.get('customer_id', '')).replace('-', '') != account:
        die('these copy candidates belong to another account')
    given = args.changes.strip()
    changes = json.loads(given if given.startswith(('[', '{')) else Path(given).read_text())
    errors = []
    if not isinstance(changes, list) or len(changes) > 1000:
        die('changes must be a bounded list')
    changes = _merge_proposal_choices(plan, changes)
    for index, change in enumerate(changes, 1):
        if not change.get('rationale'):
            die(f'creative choice #{index} requires an evidence-backed rationale')
        if change.get('action') not in {'replace', 'pause'} or not change.get('current_text'):
            die('creative choices require a supported action and the exact current text')
        if any(not str(change.get(field, '')).isdigit() for field in ('ad_group_id', 'ad_id', 'asset_id')):
            die('creative choices require exact ad group, ad and asset IDs')
        if change['action'] == 'replace':
            text = str(change.get('suggested_text') or '')
            protected = tuple(name for name in profile.get('goals', {}).get('protected_names', [])
                              if name.casefold() in change['current_text'].casefold())
            reasons = validate_copy(text, str(change.get('field_type', '')), protected_terms=protected)
            if reasons:
                errors.append({'row': index, 'asset_id': change['asset_id'], 'field': change.get('field_type'),
                               'text': text, 'characters': len(text),
                               'limit': {'HEADLINE': 30, 'DESCRIPTION': 90}.get(change.get('field_type')),
                               'reasons': list(reasons)})
    if errors:
        print(json.dumps({'saved': False, 'errors': errors}))
        raise SystemExit(2)
    columns = {'campaign_name': 'Campaign', 'ad_group_name': 'Ad group', 'field_type': 'Field',
               'current_text': 'Text now', 'suggested_text': 'New text (none: removed)', 'rationale': 'Why'}
    body = f'{len(changes)} text assets change.\n\n' + table(changes, columns)
    hand_over('proposal', f'New ad copy for {len(changes)} assets', body,
              proposal={'customer_id': account, 'changes': changes})
    print(body)


__all__ = [name for name in globals() if not name.startswith("__")]
