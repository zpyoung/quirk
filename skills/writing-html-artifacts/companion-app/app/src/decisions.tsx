import { useRef, useState } from 'react'
import type { Actions, Decision } from './types'
import { ChangeForm, statusText } from './rail'

type Group = 'Ready' | 'Blocked' | 'Settled' | 'Skipped' | 'Inactive' | 'Unknowns' | 'Exclusions' | 'Deferrals'
const groups: Group[] = ['Ready', 'Blocked', 'Settled', 'Skipped', 'Inactive', 'Unknowns', 'Exclusions', 'Deferrals']

function groupOf(decision: Decision, byId: Map<string, Decision>): Group {
  switch (decision.kind) {
    case 'unknown': return 'Unknowns'
    case 'excluded': return 'Exclusions'
    case 'deferred': return 'Deferrals'
  }
  if (decision.status !== 'open') return 'Settled'
  if (decision.hold === 'skipped') return 'Skipped'
  if (decision.hold === 'inactive') return 'Inactive'
  return decision.depends_on?.some((id) => byId.get(id)?.status !== 'confirmed' && byId.get(id)?.status !== 'assumed') ? 'Blocked' : 'Ready'
}

/** Keep the index visible, but show relationship details only for the selected branch. */
export function DecisionsPanel({ decisions, actions, questionIds }: { decisions: Decision[]; actions: Actions; questionIds: ReadonlySet<string> }) {
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [editing, setEditing] = useState(false)
  const [requested, setRequested] = useState<string | null>(null)
  const detail = useRef<HTMLHeadingElement>(null)
  // This record controls the rail, not the interview.
  const records = decisions.filter((d) => d.id !== 'ux-review')
  const byId = new Map(records.map((d) => [d.id, d]))
  const selected = selectedId ? byId.get(selectedId) : undefined
  const terms = records.filter((d) => d.kind === 'term')
  const scenarios = records.filter((d) => d.kind === 'scenario')
  const categorized = new Map<Group, Decision[]>()
  for (const decision of records) {
    const group = groupOf(decision, byId)
    const items = categorized.get(group)
    if (items) items.push(decision)
    else categorized.set(group, [decision])
  }

  function show(id: string) {
    setSelectedId(id)
    setEditing(false)
    requestAnimationFrame(() => detail.current?.focus())
  }
  const decisionLink = (id: string) => {
    const item = byId.get(id)
    return item ? <button type="button" className="link-button" onClick={() => show(id)}>{item.label}</button> : id
  }
  const branchItems = (items: Decision[]) => (
    <ul className="decision-list branch-list">
      {items.map((d) => <li key={d.id}><button type="button" className="branch-link" aria-pressed={selectedId === d.id} onClick={() => show(d.id)}>{d.label}</button></li>)}
    </ul>
  )
  const prerequisites = selected?.depends_on ?? []
  const related = selected ? records.filter((d) => d.depends_on?.includes(selected.id)) : []

  return (
    <details id="decision-map" className="panel decisions" open>
      <summary>Decisions <span className="count">({records.length})</span></summary>
      {!records.length ? <p className="muted">No decisions recorded yet.</p> : (
        <div className="decision-map">
          {groups.map((group) => {
            const items = categorized.get(group) ?? []
            if (!items.length && group !== 'Ready' && group !== 'Blocked' && group !== 'Settled') return null
            return (
              <details key={group} open={group === 'Ready' || group === 'Blocked' || group === 'Settled'}>
                <summary>{group} <span className="count">({items.length})</span></summary>
                {items.length ? branchItems(items) : <p className="muted">None</p>}
              </details>
            )
          })}
          {selected ? (
            <section className="branch-detail" aria-labelledby="selected-decision">
              <p className="muted">{groupOf(selected, byId)}{statusText(selected.status) && selected.status !== 'open' ? ` · ${statusText(selected.status)}` : ''}</p>
              <h3 ref={detail} tabIndex={-1} id="selected-decision">{selected.label}</h3>
              {selected.value ? <p>{selected.value}</p> : null}
              {selected.note ? <p className="muted">{selected.note}</p> : null}
              {prerequisites.length ? (
                <div><h4>Prerequisites</h4><ul>{prerequisites.map((id) => <li key={id}>{decisionLink(id)}{byId.has(id) ? ` · ${groupOf(byId.get(id)!, byId)}` : ''}</li>)}</ul></div>
              ) : null}
              {related.length ? (
                <div><h4>Related decisions and examples</h4><ul>{related.map((d) => <li key={d.id}>{decisionLink(d.id)}</li>)}</ul></div>
              ) : null}
              {selected.affects?.length ? (
                <div><h4>Affected work</h4><ul>{selected.affects.map((item) => <li key={`${item.label}:${item.step_id ?? ''}`}>{item.label}</li>)}</ul></div>
              ) : null}
              {questionIds.has(selected.id) ? <a href={`#round-question-${selected.id}`}>Go to question</a> : null}
              {selected.status !== 'open' && (editing ? (
                <ChangeForm key={selected.id} decision={selected} actions={actions} onDone={(sent) => {
                  setEditing(false)
                  if (sent) setRequested(selected.id)
                }} />
              ) : (
                <div className="actions">
                  <button type="button" className="link-button" onClick={() => setEditing(true)}>Change<span className="sr-only"> {selected.label}</span></button>
                  {requested === selected.id ? <span className="muted" role="status">Change requested</span> : null}
                </div>
              ))}
            </section>
          ) : null}
          {terms.length ? (
            <details open>
              <summary>Glossary <span className="count">({terms.length})</span></summary>
              <dl className="glossary-list">
                {terms.map((term) => (
                  <div key={term.id}>
                    <dt>{decisionLink(term.id)} <span className="tag tag-muted">{term.status === 'confirmed' ? 'Agreed' : term.status === 'assumed' ? 'Assumed' : 'Proposed'}</span></dt>
                    <dd>{term.value || 'Definition not yet agreed.'}</dd>
                  </div>
                ))}
              </dl>
            </details>
          ) : null}
          {scenarios.length ? (
            <details>
              <summary>Example scenarios <span className="count">({scenarios.length})</span></summary>
              {branchItems(scenarios)}
            </details>
          ) : null}
        </div>
      )}
    </details>
  )
}
