import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertCircle,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  FileText,
  FolderOpen,
  Info,
  Loader2,
  MessageSquare,
  RotateCcw,
  Search,
  Send,
  Sparkles,
  Trash2,
  UploadCloud,
} from 'lucide-react'
import { MarkdownRenderer } from '../components/MarkdownRenderer'
import { triggerNotificationRefresh } from '../lib/notifications'
import { API_BASE_URL, TOKEN_STORAGE_KEY, apiRequest } from '../lib/api'

type DocumentFileType = 'pdf' | 'docx' | 'txt'
type DocumentProcessingStatus = 'pending' | 'processing' | 'ready' | 'failed'

interface DocumentItem {
  id: string
  filename: string
  file_type: DocumentFileType
  file_size_bytes: number
  processing_status: DocumentProcessingStatus
  ingestion_stage?: string | null
  processed_chunks?: number
  total_chunks?: number
  chunk_count?: number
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
  page?: number | null
  section?: string | null
  snippet?: string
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
  references?: ChunkReference[]
  chunks?: ChunkReference[]
}

interface PersistedDocConversationItem {
  id: string
  role: 'user' | 'assistant'
  message: string
  source_references?: ChunkReference[]
}

const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.txt'] as const
const MAX_FILE_SIZE_BYTES = 1024 * 1024 * 1024 // 1 GB

const STARTER_QUESTIONS = [
  'Summarize the key takeaways',
  'List all critical figures, dates, or metrics',
  'What are the main risks or recommendations?',
] as const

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
      return 'bg-[#00E5FF]/35 text-[#111827]'
    case 'failed':
      return 'bg-[#FF2A85] text-white'
    case 'processing':
      return 'bg-[#C4B5FD] text-[#111827]'
    default:
      return 'bg-[#FFD600]/45 text-[#111827]'
  }
}

function formatIngestionLabel(doc: DocumentItem): string {
  if (doc.processing_status === 'ready') return 'Ready'
  if (doc.processing_status === 'failed') return 'Failed'
  const stage = (doc.ingestion_stage || doc.processing_status).toLowerCase()
  if (stage === 'extracting') return 'Extracting text...'
  if (stage === 'indexing') {
    const proc = doc.processed_chunks ?? 0
    const total = doc.total_chunks ?? 0
    if (total > 0) return `Indexing ${proc}/${total} chunks`
    return 'Indexing chunks...'
  }
  return doc.processing_status
}

function uploadDocumentWithProgress(
  file: File,
  onProgress: (percent: number, loadedBytes: number, totalBytes: number) => void,
): Promise<DocumentItem> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_BASE_URL}/api/v1/documents`)

    const token = localStorage.getItem(TOKEN_STORAGE_KEY)
    if (token) {
      xhr.setRequestHeader('Authorization', `Bearer ${token}`)
    }

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        const pct = Math.min(100, Math.round((event.loaded / event.total) * 100))
        onProgress(pct, event.loaded, event.total)
      }
    }

    xhr.onload = () => {
      let parsed: unknown = null
      try {
        parsed = xhr.responseText ? JSON.parse(xhr.responseText) : null
      } catch {
        parsed = null
      }

      if (xhr.status >= 200 && xhr.status < 300 && parsed) {
        resolve(parsed as DocumentItem)
        return
      }

      const detail =
        parsed && typeof parsed === 'object'
          ? (parsed as { detail?: string; message?: string }).detail ??
            (parsed as { message?: string }).message
          : null
      reject(
        new Error(
          detail || `Upload failed with status ${xhr.status}.`,
        ),
      )
    }

    xhr.onerror = () => {
      reject(
        new Error(
          'Unable to reach Synaphex backend API to upload document.',
        ),
      )
    }

    const formData = new FormData()
    formData.append('file', file)
    xhr.send(formData)
  })
}

export function DocumentsPage() {
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const [documents, setDocuments] = useState<DocumentItem[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [backendDisconnected, setBackendDisconnected] = useState(false)

  const [isDragging, setIsDragging] = useState(false)
  const [isUploading, setIsUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState<{
    percent: number
    loadedBytes: number
    totalBytes: number
    filename: string
  } | null>(null)
  const [uploadError, setUploadError] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [retryingId, setRetryingId] = useState<string | null>(null)

  const [selectedDocId, setSelectedDocId] = useState<string | null>(null)
  const [chatByDoc, setChatByDoc] = useState<
    Record<string, DocumentChatMessage[]>
  >({})
  const [loadedChatDocs, setLoadedChatDocs] = useState<Record<string, boolean>>({})
  const [expandedCiteKey, setExpandedCiteKey] = useState<string | null>(null)
  const [copiedMsgId, setCopiedMsgId] = useState<string | null>(null)
  const [question, setQuestion] = useState('')
  const [isAsking, setIsAsking] = useState(false)
  const [qaError, setQaError] = useState<string | null>(null)

  const fetchDocuments = useCallback(async (showSpinner = false) => {
    if (showSpinner) setIsLoading(true)
    setBackendDisconnected(false)
    try {
      const data = await apiRequest<DocumentsApiResponse>('/api/v1/documents')
      const list = Array.isArray(data)
        ? data
        : (data.documents ?? data.items ?? [])
      setDocuments(list)
    } catch {
      if (showSpinner) setDocuments([])
      setBackendDisconnected(true)
    } finally {
      if (showSpinner) setIsLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    async function loadInitial() {
      try {
        const data = await apiRequest<DocumentsApiResponse>('/api/v1/documents')
        if (!active) return
        const list = Array.isArray(data)
          ? data
          : (data.documents ?? data.items ?? [])
        setDocuments(list)
        setBackendDisconnected(false)
      } catch {
        if (!active) return
        setDocuments([])
        setBackendDisconnected(true)
      } finally {
        if (active) setIsLoading(false)
      }
    }
    void loadInitial()
    return () => {
      active = false
    }
  }, [])

  // Auto-poll while any uploaded document is still extracting/indexing
  useEffect(() => {
    const hasPending = documents.some(
      (doc) =>
        doc.processing_status === 'pending' ||
        doc.processing_status === 'processing',
    )
    if (!hasPending) return
    const timer = window.setInterval(() => {
      void fetchDocuments(false)
      triggerNotificationRefresh()
    }, 1500)
    return () => window.clearInterval(timer)
  }, [documents, fetchDocuments])

  // Hydrate persisted conversation history when opening a document
  useEffect(() => {
    if (!selectedDocId || loadedChatDocs[selectedDocId]) return
    let active = true
    apiRequest<PersistedDocConversationItem[]>(
      `/api/v1/documents/${encodeURIComponent(selectedDocId)}/conversations`,
    )
      .then((rows) => {
        if (!active) return
        setLoadedChatDocs((prev) => ({ ...prev, [selectedDocId]: true }))
        if (Array.isArray(rows) && rows.length > 0) {
          setChatByDoc((prev) => ({
            ...prev,
            [selectedDocId]: rows.map((r) => ({
              id: r.id,
              role: r.role === 'user' ? 'user' : 'assistant',
              content: r.message,
              references: r.source_references ?? [],
            })),
          }))
        }
      })
      .catch(() => {
        if (active) {
          setLoadedChatDocs((prev) => ({ ...prev, [selectedDocId]: true }))
        }
      })
    return () => {
      active = false
    }
  }, [selectedDocId, loadedChatDocs])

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
        `"${file.name}" exceeds the 1 GB limit (${formatFileSize(file.size)}). Please upload a file under 1 GB.`,
      )
      return
    }

    setIsUploading(true)
    setUploadProgress({
      percent: 0,
      loadedBytes: 0,
      totalBytes: file.size,
      filename: file.name,
    })

    try {
      const created = await uploadDocumentWithProgress(
        file,
        (percent, loadedBytes, totalBytes) => {
          setUploadProgress({
            percent,
            loadedBytes,
            totalBytes,
            filename: file.name,
          })
        },
      )
      setDocuments((prev) => [created, ...prev])
      setBackendDisconnected(false)
      setSelectedDocId(created.id)
    } catch (err) {
      setUploadError(
        err instanceof Error
          ? err.message
          : 'Unable to reach Synaphex backend API to upload document.',
      )
    } finally {
      setIsUploading(false)
      setUploadProgress(null)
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

  const handleRetryDocument = async (docId: string) => {
    setActionError(null)
    setRetryingId(docId)
    try {
      const updated = await apiRequest<DocumentItem>(
        `/api/v1/documents/${encodeURIComponent(docId)}/retry`,
        { method: 'POST' },
      )
      setDocuments((prev) =>
        prev.map((doc) => (doc.id === docId ? updated : doc)),
      )
    } catch (err) {
      setActionError(
        err instanceof Error
          ? err.message
          : 'Failed to retry document ingestion.',
      )
    } finally {
      setRetryingId(null)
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

  const submitQuestion = async (rawQuestion: string) => {
    if (!selectedDoc) return
    setQaError(null)
    const trimmed = rawQuestion.trim()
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
        'Based on the uploaded document, there is no information available to answer this question.'
      const refs =
        response.source_references ?? response.references ?? response.chunks ?? []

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

  const handleAskDocument = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    void submitQuestion(question)
  }

  const handleCopyAnswer = async (msgId: string, content: string) => {
    try {
      await navigator.clipboard.writeText(content)
      setCopiedMsgId(msgId)
      window.setTimeout(() => {
        setCopiedMsgId((curr) => (curr === msgId ? null : curr))
      }, 1800)
    } catch {
      // Clipboard fallback ignored
    }
  }

  return (
    <div className="space-y-6">
      {/* Header */}
      <div>
        <span className="clay-pill bg-white font-mono text-[11px] uppercase tracking-wider text-[#5B21B6]">
          Knowledge Corpus
        </span>
        <h1 className="mt-2.5 text-2xl font-extrabold tracking-tight text-[#111827] sm:text-3xl">
          Document Library
        </h1>
        <p className="mt-1 text-sm text-[#4B5563]">
          Upload private PDF, DOCX, and TXT files (up to 1 GB) for hybrid pgvector RAG
          indexing and strictly document-grounded Q&amp;A.
        </p>
      </div>

      {backendDisconnected && (
        <div
          role="status"
          className="clay-card flex items-center gap-3 px-5 py-3.5 text-xs font-semibold text-[#4B5563] sm:text-sm"
        >
          <Info className="h-4 w-4 shrink-0 text-[#5B21B6]" />
          <span>
            Backend API is currently unreachable. Showing empty document library.
          </span>
        </div>
      )}

      {/* Upload Zone */}
      <section className="clay-card p-6 sm:p-7">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-extrabold text-[#111827]">
            Upload Reference Document
          </h2>
          <span className="clay-pill bg-[#FFD600]/45 font-mono text-xs text-[#111827]">
            .pdf, .docx, .txt · Max 1 GB
          </span>
        </div>

        <div
          onDragOver={(e) => {
            e.preventDefault()
            setIsDragging(true)
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          className={`flex flex-col items-center justify-center rounded-3xl border-2 border-dashed px-6 py-10 text-center transition-colors shadow-[inset_4px_4px_10px_rgba(91,33,182,0.06),inset_-4px_-4px_10px_rgba(255,255,255,0.9)] ${
            isDragging
              ? 'border-[#5B21B6] bg-[#EDE9FE]/70'
              : 'border-[#C4B5FD] bg-[#F8F7FF]'
          }`}
        >
          <div className="mb-3 flex h-14 w-14 items-center justify-center rounded-2xl bg-[#5B21B6] text-white shadow-[0_12px_22px_-6px_rgba(91,33,182,0.4),inset_3px_3px_6px_rgba(255,255,255,0.3)]">
            {isUploading ? (
              <Loader2 className="h-6 w-6 animate-spin" />
            ) : (
              <UploadCloud className="h-6 w-6" />
            )}
          </div>
          <p className="text-sm font-extrabold text-[#111827]">
            {isUploading && uploadProgress
              ? `Uploading ${uploadProgress.filename} (${uploadProgress.percent}%)`
              : 'Drag and drop a file here, or browse from disk'}
          </p>
          <p className="mt-1 text-xs text-[#4B5563]">
            {isUploading && uploadProgress
              ? `${formatFileSize(uploadProgress.loadedBytes)} of ${formatFileSize(uploadProgress.totalBytes)}`
              : 'Streamed in 2 MB chunks directly to your isolated workspace (Max 1 GB).'}
          </p>

          {isUploading && uploadProgress && (
            <div className="mt-4 w-full max-w-md">
              <div className="h-3.5 w-full overflow-hidden rounded-full bg-[#EDE9FE] p-0.5 shadow-[inset_2px_2px_5px_rgba(17,24,39,0.08)]">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-[#5B21B6] via-[#06B6D4] to-[#00E5FF] transition-all duration-150"
                  style={{ width: `${uploadProgress.percent}%` }}
                />
              </div>
            </div>
          )}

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
            className="clay-button-secondary mt-5 !py-2.5 !px-5 text-xs disabled:cursor-not-allowed disabled:opacity-70"
          >
            Choose File
          </button>
        </div>

        {uploadError && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2.5 rounded-2xl bg-[#FF2A85]/12 px-4 py-3 text-xs font-semibold text-[#9D174D]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D91468]" />
            <span>{uploadError}</span>
          </div>
        )}
      </section>

      {/* Split Grid: Document List + Document Q&A Panel */}
      <div className="grid gap-6 lg:grid-cols-12">
        <section className="clay-card p-6 lg:col-span-7">
          <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <h2 className="text-lg font-extrabold text-[#111827]">
              Uploaded Documents
            </h2>

            <div className="relative w-full sm:w-64">
              <Search className="pointer-events-none absolute top-1/2 left-3.5 h-4 w-4 -translate-y-1/2 text-[#9CA3AF]" />
              <input
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search by filename..."
                aria-label="Search documents by filename"
                className="clay-input py-2.5 pr-3 pl-9 text-xs placeholder:text-[#9CA3AF]"
              />
            </div>
          </div>

          {actionError && (
            <div
              role="alert"
              className="mb-4 flex items-start gap-2.5 rounded-2xl bg-[#FF2A85]/12 px-4 py-3 text-xs font-semibold text-[#9D174D]"
            >
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D91468]" />
              <span>{actionError}</span>
            </div>
          )}

          {isLoading ? (
            <div className="flex items-center justify-center gap-2.5 py-12 text-sm font-semibold text-[#4B5563]">
              <Loader2 className="h-4 w-4 animate-spin text-[#5B21B6]" />
              <span>Loading documents...</span>
            </div>
          ) : filteredDocuments.length === 0 ? (
            <div className="rounded-3xl bg-[#F3F0FF]/70 px-6 py-12 text-center shadow-[inset_4px_4px_10px_rgba(91,33,182,0.06)]">
              <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-white text-[#5B21B6] shadow-sm">
                <FolderOpen className="h-5 w-5" />
              </div>
              <p className="text-sm font-extrabold text-[#111827]">
                {documents.length === 0
                  ? 'No documents uploaded yet'
                  : 'No documents match your search'}
              </p>
              <p className="mt-1 text-xs text-[#4B5563]">
                {documents.length === 0
                  ? 'Upload a PDF, DOCX, or TXT file above to index it into pgvector.'
                  : 'Try adjusting your filename search filter.'}
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {filteredDocuments.map((doc) => {
                const isSelected = doc.id === selectedDocId
                const isBusy =
                  doc.processing_status === 'pending' ||
                  doc.processing_status === 'processing'
                const progressPct =
                  doc.total_chunks && doc.total_chunks > 0
                    ? Math.min(
                        100,
                        Math.round(
                          ((doc.processed_chunks ?? 0) / doc.total_chunks) * 100,
                        ),
                      )
                    : 20

                return (
                  <div
                    key={doc.id}
                    className={`clay-interactive flex flex-col justify-between gap-3 rounded-3xl p-4 sm:flex-row sm:items-center ${
                      isSelected
                        ? 'bg-[#EDE9FE] shadow-[inset_4px_4px_8px_rgba(255,255,255,0.8),inset_-4px_-4px_8px_rgba(91,33,182,0.12)]'
                        : 'bg-[#F8F7FF] shadow-[inset_3px_3px_7px_rgba(255,255,255,0.9),inset_-3px_-3px_8px_rgba(91,33,182,0.06)]'
                    }`}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <FileText className="h-4 w-4 shrink-0 text-[#5B21B6]" />
                        <p className="truncate text-sm font-bold text-[#111827]">
                          {doc.filename}
                        </p>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-2">
                        <span className="rounded-full bg-white px-2.5 py-0.5 font-mono text-[10px] font-bold uppercase text-[#4B5563]">
                          {doc.file_type}
                        </span>
                        <span className="font-mono text-xs text-[#4B5563]">
                          {formatFileSize(doc.file_size_bytes)}
                        </span>
                        <span
                          className={`clay-pill !py-0.5 !px-2.5 font-mono text-[10px] ${getProcessingStatusClasses(doc.processing_status)}`}
                        >
                          {isBusy && (
                            <Loader2 className="h-2.5 w-2.5 animate-spin" />
                          )}
                          {formatIngestionLabel(doc)}
                        </span>
                        {doc.processing_status === 'ready' &&
                          typeof doc.chunk_count === 'number' &&
                          doc.chunk_count > 0 && (
                            <span className="rounded-full bg-white px-2.5 py-0.5 font-mono text-[10px] font-semibold text-[#5B21B6]">
                              {doc.chunk_count} chunks
                            </span>
                          )}
                      </div>

                      {isBusy && (
                        <div className="mt-2 h-2 w-full max-w-xs overflow-hidden rounded-full bg-white p-0.5">
                          <div
                            className="h-full rounded-full bg-gradient-to-r from-[#5B21B6] to-[#00E5FF] transition-all duration-300"
                            style={{ width: `${progressPct}%` }}
                          />
                        </div>
                      )}

                      {doc.processing_status === 'failed' && doc.error_message && (
                        <p className="mt-1.5 text-[11px] font-medium text-[#9D174D]">
                          {doc.error_message}
                        </p>
                      )}
                    </div>

                    <div className="flex shrink-0 items-center gap-2">
                      {doc.processing_status === 'failed' && (
                        <button
                          type="button"
                          disabled={retryingId === doc.id}
                          onClick={() => void handleRetryDocument(doc.id)}
                          className="clay-button-secondary !py-2 !px-3.5 text-xs"
                        >
                          {retryingId === doc.id ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <RotateCcw className="h-3.5 w-3.5" />
                          )}
                          Retry
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedDocId(doc.id)
                          setQaError(null)
                        }}
                        className={`${
                          isSelected
                            ? 'clay-button-primary'
                            : 'clay-button-secondary'
                        } !py-2 !px-3.5 text-xs`}
                      >
                        <MessageSquare className="h-3.5 w-3.5" />
                        Ask
                      </button>

                      <button
                        type="button"
                        disabled={deletingId === doc.id}
                        onClick={() => void handleDeleteDocument(doc.id)}
                        aria-label={`Delete ${doc.filename}`}
                        className="clay-interactive inline-flex h-9 w-9 items-center justify-center rounded-full bg-white text-[#D91468] shadow-[0_6px_14px_-4px_rgba(255,42,133,0.22),inset_2px_2px_4px_rgba(255,255,255,0.9)] hover:bg-[#FF2A85] hover:text-white disabled:opacity-50 cursor-pointer"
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
        <aside className="clay-card flex flex-col justify-between p-6 lg:col-span-5">
          <div>
            <div className="mb-4 flex items-center justify-between gap-2 border-b border-[#EDE9FE] pb-3">
              <div className="min-w-0">
                <h2 className="text-base font-extrabold text-[#111827]">
                  Document Q&amp;A
                </h2>
                <p className="truncate text-xs text-[#4B5563]">
                  {selectedDoc
                    ? `Active: ${selectedDoc.filename}`
                    : 'Select a ready document to ask questions.'}
                </p>
              </div>
              {selectedDoc && (
                <span
                  className={`clay-pill shrink-0 !py-0.5 !px-2.5 font-mono text-[10px] ${getProcessingStatusClasses(selectedDoc.processing_status)}`}
                >
                  {formatIngestionLabel(selectedDoc)}
                </span>
              )}
            </div>

            {qaError && (
              <div
                role="alert"
                className="mb-4 flex items-start gap-2.5 rounded-2xl bg-[#FF2A85]/12 px-3.5 py-2.5 text-xs font-semibold text-[#9D174D]"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#D91468]" />
                <span>{qaError}</span>
              </div>
            )}

            {!selectedDoc ? (
              <div className="rounded-3xl bg-[#F3F0FF]/70 px-5 py-12 text-center shadow-[inset_4px_4px_10px_rgba(91,33,182,0.06)]">
                <MessageSquare className="mx-auto mb-2.5 h-6 w-6 text-[#5B21B6]" />
                <p className="text-xs leading-relaxed text-[#4B5563]">
                  Select a document with status{' '}
                  <code className="rounded bg-white px-1.5 py-0.5 font-bold text-[#111827]">
                    ready
                  </code>{' '}
                  from the list to ask strictly grounded questions against its
                  indexed excerpts.
                </p>
              </div>
            ) : currentMessages.length === 0 ? (
              <div className="space-y-4 rounded-3xl bg-[#F3F0FF]/70 p-5 text-center shadow-[inset_4px_4px_10px_rgba(91,33,182,0.06)]">
                <p className="text-xs leading-relaxed text-[#4B5563]">
                  Ask a question about{' '}
                  <strong className="text-[#111827]">
                    {selectedDoc.filename}
                  </strong>
                  . Answers use only document excerpts—zero outside assumptions.
                </p>

                {selectedDoc.processing_status === 'ready' && (
                  <div className="space-y-2 text-left">
                    <p className="flex items-center gap-1.5 font-mono text-[10px] font-bold uppercase text-[#5B21B6]">
                      <Sparkles className="h-3 w-3" />
                      Suggested Questions
                    </p>
                    <div className="flex flex-col gap-2">
                      {STARTER_QUESTIONS.map((starter) => (
                        <button
                          key={starter}
                          type="button"
                          disabled={isAsking}
                          onClick={() => void submitQuestion(starter)}
                          className="clay-interactive rounded-2xl bg-white px-3.5 py-2 text-left text-xs font-semibold text-[#111827] shadow-xs hover:bg-[#EDE9FE] hover:text-[#5B21B6] cursor-pointer"
                        >
                          {starter}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="max-h-[26rem] space-y-3 overflow-y-auto pr-1">
                {currentMessages.map((msg) => (
                  <div
                    key={msg.id}
                    className={`rounded-3xl p-4 text-xs leading-relaxed ${
                      msg.role === 'user'
                        ? 'ml-6 bg-gradient-to-br from-[#5B21B6] to-[#6D28D9] text-white shadow-md'
                        : 'mr-2 bg-[#F8F7FF] text-[#111827] shadow-[inset_3px_3px_6px_rgba(255,255,255,0.9),inset_-3px_-3px_6px_rgba(91,33,182,0.06)]'
                    }`}
                  >
                    {msg.role === 'assistant' ? (
                      <>
                        <div className="mb-2 flex items-center justify-between">
                          <span className="font-mono text-[10px] font-bold uppercase text-[#5B21B6]">
                            Document Answer
                          </span>
                          <button
                            type="button"
                            onClick={() => void handleCopyAnswer(msg.id, msg.content)}
                            aria-label="Copy answer"
                            className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 font-mono text-[10px] font-bold text-[#4B5563] shadow-xs hover:text-[#5B21B6] cursor-pointer"
                          >
                            {copiedMsgId === msg.id ? (
                              <>
                                <Check className="h-3 w-3 text-[#0891B2]" />
                                Copied
                              </>
                            ) : (
                              <>
                                <Copy className="h-3 w-3" />
                                Copy
                              </>
                            )}
                          </button>
                        </div>
                        <MarkdownRenderer
                          content={msg.content}
                          className="!text-xs !space-y-2 text-[#111827]"
                        />
                      </>
                    ) : (
                      <p className="whitespace-pre-line">{msg.content}</p>
                    )}

                    {msg.references && msg.references.length > 0 && (
                      <div className="mt-3 space-y-2 border-t border-[#EDE9FE] pt-2.5">
                        <p className="font-mono text-[10px] font-bold uppercase text-[#4B5563]">
                          Verified Document Citations
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                          {msg.references.map((ref, idx) => {
                            const citeKey = `${msg.id}-cite-${ref.chunk_id ?? idx}`
                            const isExpanded = expandedCiteKey === citeKey
                            const label =
                              ref.page != null
                                ? `Page ${ref.page} · Chunk #${ref.chunk_index ?? idx}`
                                : ref.section
                                  ? `${ref.section.slice(0, 22)} · #${ref.chunk_index ?? idx}`
                                  : `Chunk #${ref.chunk_index ?? idx + 1}`
                            return (
                              <button
                                key={citeKey}
                                type="button"
                                onClick={() =>
                                  setExpandedCiteKey((prev) =>
                                    prev === citeKey ? null : citeKey,
                                  )
                                }
                                className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 font-mono text-[10px] font-bold transition-colors cursor-pointer ${
                                  isExpanded
                                    ? 'bg-[#5B21B6] text-white'
                                    : 'bg-white text-[#5B21B6] shadow-xs hover:bg-[#EDE9FE]'
                                }`}
                              >
                                <span>{label}</span>
                                {isExpanded ? (
                                  <ChevronUp className="h-3 w-3" />
                                ) : (
                                  <ChevronDown className="h-3 w-3" />
                                )}
                              </button>
                            )
                          })}
                        </div>

                        {msg.references.map((ref, idx) => {
                          const citeKey = `${msg.id}-cite-${ref.chunk_id ?? idx}`
                          if (expandedCiteKey !== citeKey) return null
                          const quoteText = ref.excerpt ?? ref.snippet ?? ref.content
                          return (
                            <div
                              key={`${citeKey}-quote`}
                              className="rounded-2xl bg-white p-3 text-[11px] text-[#111827] shadow-xs"
                            >
                              <div className="mb-1 flex flex-wrap items-center gap-2 font-mono text-[10px] font-bold text-[#5B21B6]">
                                <span>
                                  Chunk #{ref.chunk_index ?? idx}
                                  {ref.page != null ? ` · Page ${ref.page}` : ''}
                                  {ref.section ? ` · ${ref.section}` : ''}
                                </span>
                              </div>
                              {quoteText && (
                                <blockquote className="border-l-2 border-[#00E5FF] pl-2.5 text-[11px] leading-relaxed text-[#4B5563]">
                                  “{quoteText}”
                                </blockquote>
                              )}
                            </div>
                          )
                        })}
                      </div>
                    )}
                  </div>
                ))}

                {isAsking && (
                  <div className="mr-8 flex items-center gap-2 rounded-3xl bg-[#F8F7FF] px-4 py-3 text-xs font-semibold text-[#5B21B6] shadow-[inset_3px_3px_6px_rgba(255,255,255,0.9)]">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Searching document excerpts and verifying facts...
                  </div>
                )}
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
              className="clay-input resize-none px-4 py-2.5 text-xs placeholder:text-[#9CA3AF] disabled:cursor-not-allowed disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={!selectedDoc || isAsking}
              className="clay-button-primary w-full justify-center !py-3 text-xs disabled:cursor-not-allowed disabled:opacity-60"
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
