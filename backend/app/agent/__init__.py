"""IHSA 2.0 agentic assistant: a bounded supervisor that classifies each request, scores its confidence,
plans the work and hands it to specialist components (claims, benefits, policy, documents, readiness,
human support). Specialists reuse the existing allow-listed tools and retrieval, so identity, permission,
ownership and audit checks stay exactly where they were. Nothing here can approve, deny or decide coverage."""
