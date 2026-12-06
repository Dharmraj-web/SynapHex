import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  FileText,
  FolderOpen,
  Info,
  Loader2,
  MessageSquare,
  Search,
  Send,
  Trash2,
  UploadCloud,
} from 'lucide-react'
import { apiRequest } from '../lib/api'

type DocumentFileType = 'pdf' | 'docx' | 'txt'
type DocumentProcessingStatus = 'pending' | 'processing' | 'ready' | 'failed'

interface DocumentItem {
  id: string
  filename: string
  file_type: DocumentFileType
  file_size_bytes: number
  processing_status: DocumentProcessingStatus
  error_message?: string | null
  created_at: string
}

type DocumentsApiResponse =
  | DocumentItem[]
  | {
      documents?: DocumentItem[]
      items?: DocumentItem[]
    }

interface ChunkReference {
  chunk_id?: string
  chunk_index?: number
  page?: number
  excerpt?: string
  content?: string
}

interface DocumentChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  references?: ChunkReference[]
}

interface AskDocumentResponse {
  answer?: string
  message?: string
  response?: string
  source_references?: ChunkReference[]
  sources?: ChunkReference[]
  chunks?: ChunkReference[]
}

const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.txt'] as const
const MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024 * 1024 // 5 GB

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  if (bytes < 1024 * 1024 * 1024) {
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
  }
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`
}

function getProcessingStatusClasses(status: DocumentProcessingStatus): string {
  switch (status) {
    case 'ready':
      return 'border-[#0CA678]/25 bg-[#0CA678]/10 text-[#0CA678]'
    case 'failed':
      return 'border-[#FA5252]/25 bg-[#FA5252]/10 text-[#FA5252]'
    case 'processing':
      return 'border-[#3B5BDB]/25 bg-[#3B5BDB]/10 text-[#3B5BDB]'
    default:
      return 'border-[#F59F00]/30 bg-[#F59F00]/12 text-[#B45309]'
  }
}

export function DocumentsPage() {
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [backendDisconnected, setBackendDisconnected] = useState(false)

  const [isDragging, setIsDragging] = useState(false)
  const [isUploading, setIsUploading] = useState(false)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  const [selectedDocId, setSelectedDocId] = useState<string | null>(null)
  const [chatByDoc, setChatByDoc] = useState<
    Record<string, DocumentChatMessage[]>
  >({})
  const [question, setQuestion] = useState('')
  const [isAsking, setIsAsking] = useState(false)
  const [qaError, setQaError] = useState<string | null>(null)

  const fetchDocuments = useCallback(async () => {
    setIsLoading(true)
    setBackendDisconnected(false)
    try {
      const data = await apiRequest<DocumentsApiResponse>('/api/v1/documents')
      const list = Array.isArray(data)
        ? data
        : (data.documents ?? data.items ?? [])
      setDocuments(list)
    } catch {
      setDocuments([])
      setBackendDisconnected(true)
    } finally {
      setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    void fetchDocuments()
  }, [fetchDocuments])

  const validateAndUploadFile = async (file: File) => {
    setUploadError(null)
    setActionError(null)

    const lowerName = file.name.toLowerCase()
    const hasValidExtension = ALLOWED_EXTENSIONS.some((ext) =>
      lowerName.endsWith(ext),
    )

    if (!hasValidExtension) {
      setUploadError(
        `Unsupported file format for "${file.name}". Allowed formats: .pdf, .docx, .txt.`,
      )
      return
    }

    if (file.size <= 0) {
      setUploadError(`"${file.name}" is empty and cannot be indexed.`)
      return
    }

    if (file.size > MAX_FILE_SIZE_BYTES) {
      setUploadError(
        `"${file.name}" exceeds the 5 GB limit (${formatFileSize(file.size)}).`,
      )
      return
    }

    const formData = new FormData()
    formData.append('file', file)

    setIsUploading(true)
    try {
      const created = await apiRequest<DocumentItem>('/api/v1/documents', {
        method: 'POST',
        body: formData,
      })
      setDocuments((prev) => [created, ...prev])
      setBackendDisconnected(false)
      if (created.processing_status === 'ready') {
        setSelectedDocId(created.id)
      }
    } catch (err) {
      setUploadError(
        err instanceof Error
          ? err.message
          : 'Unable to reach Synaphex backend API to upload document.',
      )
    } finally {
      setIsUploading(false)
      if (fileInputRef.current) {
        fileInputRef.current.value = ''
      }
    }
  }

  const handleFileInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      void validateAndUploadFile(file)
    }
  }

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    setIsDragging(false)
    const file = e.dataTransfer.files?.[0]
    if (file) {
      void validateAndUploadFile(file)
    }
  }

  const handleDeleteDocument = async (docId: string) => {
    setActionError(null)
    setDeletingId(docId)
    try {
      await apiRequest<void>(`/api/v1/documents/${encodeURIComponent(docId)}`, {
        method: 'DELETE',
      })
      setDocuments((prev) => prev.filter((doc) => doc.id !== docId))
      if (selectedDocId === docId) {
        setSelectedDocId(null)
      }
    } catch (err) {
      setActionError(
        err instanceof Error
          ? err.message
          : 'Failed to delete document from backend.',
      )
    } finally {
      setDeletingId(null)
    }
  }

  const filteredDocuments = useMemo(() => {
    const normalized = searchQuery.trim().toLowerCase()
    if (!normalized) return documents
    return documents.filter((doc) =>
      doc.filename.toLowerCase().includes(normalized),
    )
  }, [documents, searchQuery])

  const selectedDoc = useMemo(
    () => documents.find((doc) => doc.id === selectedDocId) ?? null,
    [documents, selectedDocId],
  )

  const currentMessages = selectedDoc ? (chatByDoc[selectedDoc.id] ?? []) : []

  const handleAskDocument = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!selectedDoc) return

    setQaError(null)
    const trimmed = question.trim()
    if (!trimmed) {
      setQaError('Please enter a question about the selected document.')
      return
    }

    if (selectedDoc.processing_status !== 'ready') {
      setQaError(
        `Document "${selectedDoc.filename}" is currently "${selectedDoc.processing_status}". Q&A requires status "ready".`,
      )
      return
    }

    const userMsg: DocumentChatMessage = {
      id: `user-${Date.now()}`,
      role: 'user',
      content: trimmed,
    }

    setChatByDoc((prev) => ({
      ...prev,
      [selectedDoc.id]: [...(prev[selectedDoc.id] ?? []), userMsg],
    }))
    setQuestion('')
    setIsAsking(true)

    try {
      const response = await apiRequest<AskDocumentResponse>(
        `/api/v1/documents/${encodeURIComponent(selectedDoc.id)}/ask`,
        {
          method: 'POST',
          body: JSON.stringify({ question: trimmed }),
        },
      )

      const replyText =
        response.answer ??
        response.message ??
        response.response ??
        'No response content returned.'
      const refs =
        response.source_references ?? response.sources ?? response.chunks ?? []

      const assistantMsg: DocumentChatMessage = {
        id: `assistant-${Date.now()}`,
        role: 'assistant',
        content: replyText,
        references: refs,
      }

      setChatByDoc((prev) => ({
        ...prev,
        [selectedDoc.id]: [...(prev[selectedDoc.id] ?? []), assistantMsg],
      }))
    } catch (err) {
      setQaError(
        err instanceof Error
          ? err.message
          : 'Unable to reach Synaphex backend API for document Q&A.',
      )
    } finally {
      setIsAsking(false)
    }
  }

  return (
    <div className="space-y-8">
      {/* Header */}
      <div>
        <p className="font-mono text-xs font-semibold uppercase tracking-wider text-[#3B5BDB]">
          Knowledge Corpus
        </p>
        <h1 className="mt-1 text-2xl font-bold tracking-tight text-[#1A202C] sm:text-3xl">
          Document Library
        </h1>
        <p className="mt-1 text-sm text-[#4A5568]">
          Upload private PDF, DOCX, and TXT files for pgvector hybrid RAG
          indexing and grounded Q&amp;A.
        </p>
      </div>

      {backendDisconnected && (
        <div
          role="status"
          className="glass-panel flex items-center gap-3 !rounded-2xl border border-[#3B5BDB]/20 px-4 py-3 text-xs text-[#4A5568] sm:text-sm"
        >
          <Info className="h-4 w-4 shrink-0 text-[#3B5BDB]" />
          <span>
            Backend API not connected yet (Phase 3). Showing empty document
            library.
          </span>
        </div>
      )}

      {/* Upload Zone */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-bold text-[#1A202C]">
            Upload Reference Document
          </h2>
          <span className="font-mono text-xs text-[#4A5568]">
            .pdf, .docx, .txt · Max 5 GB
          </span>
        </div>

        <div
          onDragOver={(e) => {
            e.preventDefault()
            setIsDragging(true)
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition-colors ${
            isDragging
              ? 'border-[#3B5BDB] bg-[#3B5BDB]/[0.06]'
              : 'border-[#CBD5E1] bg-[#F8FAFC]/80'
          }`}
        >
          <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
            {isUploading ? (
              <Loader2 className="h-6 w-6 animate-spin" />
            ) : (
              <UploadCloud className="h-6 w-6" />
            )}
          </div>
          <p className="text-sm font-semibold text-[#1A202C]">
            {isUploading
              ? 'Uploading document...'
              : 'Drag and drop a file here, or browse from disk'}
          </p>
          <p className="mt-1 text-xs text-[#4A5568]">
            Files are scoped strictly to your authenticated user workspace.
          </p>

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.txt"
            onChange={handleFileInputChange}
            disabled={isUploading}
            className="hidden"
          />

          <button
            type="button"
            disabled={isUploading}
            onClick={() => fileInputRef.current?.click()}
            className="clay-button-secondary mt-5 !py-2 !px-4 text-xs disabled:cursor-not-allowed disabled:opacity-70"
          >
            Choose File
          </button>
        </div>

        {uploadError && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2.5 rounded-2xl border border-[#FA5252]/30 bg-[#FA5252]/10 px-4 py-3 text-xs text-[#B91C1C]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FA5252]" />
            <span>{uploadError}</span>
          </div>
        )}
      </section>

      {/* Split Grid: Document List + Document Q&A Panel */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Document List & Search */}
        <section className="clay-card p-6 lg:col-span-7">
          <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <h2 className="text-lg font-bold text-[#1A202C]">
              Uploaded Documents
            </h2>

            <div className="relative w-full sm:w-64">
              <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[#94A3B8]" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search by filename..."
                aria-label="Search documents by filename"
                className="w-full rounded-xl border border-[#CBD5E1]/90 bg-white py-2 pr-3 pl-9 text-xs text-[#1A202C] placeholder:text-[#94A3B8] focus:border-[#4C6EF5] focus:ring-3 focus:ring-[#4C6EF5]/10 focus:outline-none"
              />
            </div>
          </div>

          {actionError && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2.5 rounded-2xl border border-[#FA5252]/30 bg-[#FA5252]/10 px-4 py-3 text-xs text-[#B91C1C]"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FA5252]" />
              <span>{actionError}</span>
            </div>
          )}

          {isLoading ? (
            <div className="flex items-center justify-center gap-2.5 py-12 text-sm text-[#4A5568]">
              <Loader2 className="h-4 w-4 animate-spin text-[#3B5BDB]" />
              <span>Loading documents...</span>
            </div>
          ) : filteredDocuments.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-[#CBD5E1] bg-[#F8FAFC]/80 px-6 py-12 text-center">
              <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[#3B5BDB]/10 text-[#3B5BDB]">
                <FolderOpen className="h-5 w-5" />
              </div>
              <p className="text-sm font-semibold text-[#1A202C]">
                {documents.length === 0
                  ? 'No documents uploaded yet'
                  : 'No documents match your search'}
              </p>
              <p className="mt-1 text-xs text-[#4A5568]">
                {documents.length === 0
                  ? 'Upload a PDF, DOCX, or TXT file above to index it into pgvector.'
                  : 'Try adjusting your filename search filter.'}
              </p>
            </div>
          ) : (
            <div className="divide-y divide-[#E2E8F0]">
              {filteredDocuments.map((doc) => {
                const isSelected = doc.id === selectedDocId
                return (
                  <div
                    key={doc.id}
                    className={`flex flex-col justify-between gap-3 py-4 first:pt-1 last:pb-1 sm:flex-row sm:items-center ${
                      isSelected ? 'rounded-xl bg-[#3B5BDB]/[0.04] px-2' : ''
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <FileText className="h-4 w-4 shrink-0 text-[#3B5BDB]" />
                        <p className="truncate text-sm font-semibold text-[#1A202C]">
                          {doc.filename}
                        </p>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-2">
                        <span className="rounded-md border border-[#CBD5E1] bg-white px-2 py-0.5 font-mono text-[10px] font-semibold uppercase text-[#4A5568]">
                          {doc.file_type}
                        </span>
                        <span className="font-mono text-xs text-[#4A5568]">
                          {formatFileSize(doc.file_size_bytes)}
                        </span>
                        <span
                          className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-medium capitalize ${getProcessingStatusClasses(doc.processing_status)}`}
                        >
                          {doc.processing_status}
                        </span>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedDocId(doc.id)
                          setQaError(null)
                        }}
                        className={`clay-button-secondary !py-1.5 !px-3 text-xs ${
                          isSelected ? '!border-[#3B5BDB]/50 !text-[#3B5BDB]' : ''
                        }`}
                      >
                        <MessageSquare className="h-3.5 w-3.5" />
                        Ask
                      </button>

                      <button
                        type="button"
                        disabled={deletingId === doc.id}
                        onClick={() => void handleDeleteDocument(doc.id)}
                        aria-label={`Delete ${doc.filename}`}
                        className="inline-flex items-center justify-center rounded-xl border border-[#FA5252]/25 bg-white p-2 text-[#FA5252] transition-colors hover:bg-[#FA5252]/10 disabled:opacity-50"
                      >
                        {deletingId === doc.id ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin" />
                        ) : (
                          <Trash2 className="h-3.5 w-3.5" />
                        )}
                      </button>
                    </div>
                  </div>
                )
              })}
            </div>
          )}
        </section>

        {/* Document Q&A Panel */}
        <aside className="glass-panel flex flex-col justify-between p-6 lg:col-span-5">
          <div>
            <div className="mb-4 flex items-center justify-between gap-2 border-b border-white/80 pb-3">
              <div>
                <h2 className="text-base font-bold text-[#1A202C]">
                  Document Q&amp;A
                </h2>
                <p className="text-xs text-[#4A5568]">
                  {selectedDoc
                    ? `Active: ${selectedDoc.filename}`
                    : 'Select a ready document to ask questions.'}
                </p>
              </div>
              {selectedDoc && (
                <span
                  className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-medium capitalize ${getProcessingStatusClasses(selectedDoc.processing_status)}`}
                >
                  {selectedDoc.processing_status}
                </span>
              )}
            </div>

            {qaError && (
              <div
                role="alert"
                className="mb-4 flex items-start gap-2.5 rounded-2xl border border-[#FA5252]/30 bg-[#FA5252]/10 px-3.5 py-2.5 text-xs text-[#B91C1C]"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#FA5252]" />
                <span>{qaError}</span>
              </div>
            )}

            {!selectedDoc ? (
              <div className="rounded-2xl border border-dashed border-[#CBD5E1] bg-white/60 px-5 py-12 text-center">
                <MessageSquare className="mx-auto mb-2.5 h-6 w-6 text-[#3B5BDB]" />
                <p className="text-xs leading-relaxed text-[#4A5568]">
                  Select a document with status{' '}
                  <code className="rounded bg-white px-1.5 py-0.5">ready</code>{' '}
                  from the list to ask grounded questions against its indexed
                  chunks.
                </p>
              </div>
            ) : currentMessages.length === 0 ? (
              <div className="rounded-2xl border border-white/80 bg-white/65 px-5 py-10 text-center">
                <p className="text-xs leading-relaxed text-[#4A5568]">
                  Ask a question about{' '}
                  <strong className="text-[#1A202C]">
                    {selectedDoc.filename}
                  </strong>
                  . Answers include retrieved chunk citations from pgvector.
                </p>
              </div>
            ) : (
              <div className="max-h-96 space-y-3 overflow-y-auto pr-1">
                {currentMessages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`rounded-2xl p-3.5 text-xs leading-relaxed ${
                      msg.role === 'user'
                        ? 'ml-6 bg-[#3B5BDB] text-white'
                        : 'mr-4 border border-[#E2E8F0] bg-white/90 text-[#1A202C]'
                    }`}
                  >
                    <p className="whitespace-pre-line">{msg.content}</p>
                    {msg.references && msg.references.length > 0 && (
                      <div className="mt-2.5 space-y-1.5 border-t border-[#E2E8F0] pt-2">
                        <p className="font-mono text-[10px] font-semibold uppercase text-[#4A5568]">
                          Source Chunk References
                        </p>
                        {msg.references.map((ref, idx) => (
                          <div
                            key={ref.chunk_id ?? `${msg.id}-ref-${idx}`}
                            className="rounded-lg bg-[#F8FAFC] p-2 font-mono text-[11px] text-[#4A5568]"
                          >
                            <span className="font-semibold text-[#3B5BDB]">
                              Chunk{' '}
                              {ref.chunk_index !== undefined
                                ? `#${ref.chunk_index}`
                                : idx + 1}
                              {ref.page !== undefined ? ` · p.${ref.page}` : ''}
                            </span>
                            {(ref.excerpt ?? ref.content) && (
                              <p className="mt-1 line-clamp-2 font-sans text-[11px] text-[#4A5568]">
                                {ref.excerpt ?? ref.content}
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <form onSubmit={handleAskDocument} className="mt-4 space-y-2.5 pt-3">
            <textarea
              rows={2}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={!selectedDoc || isAsking}
              placeholder={
                selectedDoc
                  ? 'Ask a specific question about this document...'
                  : 'Select a document first...'
              }
              className="w-full resize-none rounded-2xl border border-[#CBD5E1]/90 bg-white/95 px-3.5 py-2.5 text-xs text-[#1A202C] placeholder:text-[#94A3B8] focus:border-[#4C6EF5] focus:ring-3 focus:ring-[#4C6EF5]/10 focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={!selectedDoc || isAsking}
              className="clay-button-primary w-full justify-center !py-2.5 text-xs disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isAsking ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Querying Document...
                </>
              ) : (
                <>
                  <Send className="h-3.5 w-3.5" />
                  Ask Document
                </>
              )}
            </button>
          </form>
        </aside>
      </div>
    </div>
  )
}
