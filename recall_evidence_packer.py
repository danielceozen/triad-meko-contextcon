import re
from typing import Dict, List, Any, Tuple, Optional

def _clean_snippet(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text.strip()
    cut = text[:max_chars]
    last_space = cut.rfind(' ')
    if last_space > max_chars * 0.7:
        cut = cut[:last_space]
    if cut.endswith(('.', '!', '?', ';')):
        return cut.strip()
    last_punct = max((cut.rfind(p) for p in '.!?;'), default=-1)
    if last_punct > max_chars * 0.6:
        return cut[:last_punct + 1].strip()
    return cut.strip() + '...'

def _extract_key_terms(task: str) -> List[str]:
    if not task:
        return []
    text = re.sub(r'[^a-zA-Z0-9\s]', ' ', task.lower())
    words = re.findall(r'\b[a-z]{4,}\b', text)
    common = {'this', 'that', 'with', 'from', 'have', 'what', 'when', 'where', 'there', 'their', 'about', 'would', 'could', 'should'}
    filtered = [w for w in words if w not in common]
    seen = set()
    unique = []
    for w in filtered:
        if w not in seen:
            seen.add(w)
            unique.append(w)
    return unique[:8]

def _normalize_hits(raw_hits: Dict) -> List[Dict]:
    if not isinstance(raw_hits, dict):
        return []
    if 'results' in raw_hits:
        res = raw_hits['results']
        if isinstance(res, list):
            return res
        if isinstance(res, dict):
            if 'results' in res and isinstance(res['results'], list):
                return res['results']
            if 'memories' in res and isinstance(res['memories'], list):
                return res['memories']
            return [res]
    for k in ('memories', 'hits', 'items'):
        if k in raw_hits and isinstance(raw_hits[k], list):
            return raw_hits[k]
    return []

def extract_recall_evidence(raw_hits: Dict, exclude_conv_id: Optional[str] = None, limit: int = 3, max_total_chars: int = 900) -> Dict:
    if not isinstance(raw_hits, dict):
        return {'count': 0, 'ids': [], 'snippets': []}
    normalized = _normalize_hits(raw_hits)
    hits = []
    seen = set()
    for item in normalized:
        if not isinstance(item, dict):
            continue
        mem_id = item.get('id') or item.get('memory_id') or item.get('memoryId') or item.get('key')
        if not mem_id or not isinstance(mem_id, str):
            continue
        conv_id = item.get('conversation_id') or item.get('conversationId') or item.get('conv_id')
        if exclude_conv_id and str(conv_id or '') == str(exclude_conv_id):
            continue
        if mem_id in seen:
            continue
        seen.add(mem_id)
        content = (item.get('content') or item.get('snippet') or
                   item.get('text') or item.get('memory') or '')
        if isinstance(content, str) and content.strip():
            hits.append((mem_id, content.strip()))
    hits.sort(key=lambda x: len(x[1]), reverse=True)
    selected = hits[:limit]
    snippets = []
    total = 0
    for _, content in selected:
        if total >= max_total_chars:
            break
        remaining = max_total_chars - total
        snippet = _clean_snippet(content, min(remaining, 280))
        if snippet:
            snippets.append(snippet)
            total += len(snippet) + 1
    ids = [k for k, _ in selected[:len(snippets)]]
    return {
        'count': len(snippets),
        'ids': ids,
        'snippets': snippets
    }

def build_leo_recall_summary(evidence: Dict, task: str) -> str:
    if not isinstance(evidence, dict):
        evidence = {'count': 0, 'ids': [], 'snippets': []}
    count = evidence.get('count', 0)
    ids = evidence.get('ids', [])
    snippets = evidence.get('snippets', [])
    if not isinstance(ids, list):
        ids = []
    if not isinstance(snippets, list):
        snippets = []
    parts = [f"Recall evidence: verified {count} prior memory hit(s)."]
    if ids:
        parts.append(f"Memory IDs: {', '.join(ids)}")
    parts.append("Recalled snippets:")
    for i, snip in enumerate(snippets, 1):
        parts.append(f"[{i}] {snip}")
    terms = _extract_key_terms(task)
    if terms:
        covered = []
        all_text = ' '.join(snippets).lower()
        for term in terms:
            if term.lower() in all_text:
                covered.append(term)
        coverage = f"Coverage: {len(covered)}/{len(terms)} key terms verified ({', '.join(covered)})"
        parts.append(coverage)
    summary = '\n'.join(parts)
    if len(summary) > 900:
        summary = _clean_snippet(summary, 890)
    return summary

def enforce_complete_recall(summary: str, min_ids: int = 1, required_terms: Optional[List[str]] = None) -> Tuple[bool, List[str]]:
    if not isinstance(summary, str):
        return False, ["Invalid summary type"]
    issues = []
    count_match = re.search(r'verified\s+(\d+)\s+prior', summary.lower())
    if count_match:
        recalled_count = int(count_match.group(1))
        if recalled_count < min_ids:
            issues.append(f"Insufficient recall count: {recalled_count} < {min_ids}")
    else:
        issues.append("Could not parse recall count")
    id_match = re.search(r'Memory IDs:\s*([^\n]+)', summary)
    if id_match:
        id_list = [x.strip() for x in id_match.group(1).split(',')]
        if len([x for x in id_list if x]) < min_ids:
            issues.append("Fewer unique IDs than required")
    else:
        issues.append("No Memory IDs section found")
    if required_terms and isinstance(required_terms, list):
        lower_summary = summary.lower()
        missing = [t for t in required_terms if t.lower() not in lower_summary]
        if missing:
            issues.append(f"Missing required terms: {missing}")
    if not issues and "Coverage:" in summary:
        cov_match = re.search(r'Coverage:\s*(\d+)/(\d+)', summary)
        if cov_match:
            found, total = int(cov_match.group(1)), int(cov_match.group(2))
            if found == 0 and total > 0:
                issues.append("Zero key term coverage")
    complete = len(issues) == 0
    return complete, issues
