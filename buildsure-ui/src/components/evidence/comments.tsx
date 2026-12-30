import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/field'
import { Loaded } from '@/components/ui/page'
import { api, unwrap, useAction, useApi } from '@/services/api'
import { timeAgo } from '@/utils/format'

interface Props { type: 'DOCUMENT' | 'FINDING' | 'SUBMITTAL' | 'MARKUP'; id: string; canComment: boolean }

export function Comments({ type, id, canComment }: Props) {
  const list = useApi('/api/v1/comments', { params: { query: { target_type: type, target_id: id } } })
  const [body, setBody] = useState('')
  const add = useAction((text: string) => unwrap(api.POST('/api/v1/comments', { body: { target_type: type, target_id: id, body: text } })), { onSuccess: () => setBody('') })
  return (
    <div className="space-y-3">
      <Loaded query={list} rows={1}>{(items) => items.length ? (
        <ul className="space-y-3">{items.map((c) => (
          <li key={c.id} className="text-sm"><span className="font-medium">{c.user.name}</span> <span className="text-xs text-ink-soft">{timeAgo(c.created_at)}</span><p className="mt-0.5 whitespace-pre-wrap">{c.body}</p></li>
        ))}</ul>
      ) : <p className="text-sm text-ink-soft">No comments yet.</p>}</Loaded>
      {canComment && (
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (body.trim()) add.mutate(body.trim()) }}>
          <Textarea aria-label="Add a comment" placeholder="Add a comment" className="min-h-16" value={body} onChange={(e) => setBody(e.target.value)} />
          <Button type="submit" variant="secondary" busy={add.isPending} disabled={!body.trim()}>Comment</Button>
        </form>
      )}
    </div>
  )
}
