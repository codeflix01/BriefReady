import React, { useRef, useState } from 'react';
import {
  Upload,
  Image as ImageIcon,
  FileText,
  Mic,
  Link2,
  MessageSquarePlus,
  Trash2,
  Loader2,
  CheckCircle2,
  AlertTriangle,
  Camera,
  RefreshCw,
} from 'lucide-react';
import { api } from '../services/api';
import type { ExtractedSourcePreview, SourceDoc } from '../types/api';

export interface StagedMaterialItem {
  id: string;
  kind: 'whatsapp_screenshot' | 'email_screenshot' | 'image' | 'audio' | 'document' | 'url' | 'pasted_text';
  title: string;
  file?: File;
  previewUrl?: string;
  url?: string;
  text?: string;
  audioConsent?: boolean;
  status: 'ready' | 'extracting' | 'extracted' | 'warning' | 'error';
  extracted?: ExtractedSourcePreview;
  error?: string;
}

interface SupportingMaterialsPanelProps {
  mode: 'project' | 'staged' | 'guest';
  projectId?: string;
  existingSources?: SourceDoc[];
  currentUserId?: string;
  currentUserRole?: 'freelancer' | 'customer';
  stagedItems?: StagedMaterialItem[];
  onStagedChange?: (items: StagedMaterialItem[]) => void;
  onProjectSourcesUpdated?: () => Promise<void> | void;
  onRunAnalysis?: () => Promise<void> | void;
  analyzing?: boolean;
  compact?: boolean;
}

type InputTab = 'file' | 'screenshot' | 'image' | 'audio' | 'url' | 'text';

const AUDIO_EXTS = ['.mp3', '.wav', '.m4a', '.ogg', '.webm'];
const IMAGE_EXTS = ['.png', '.jpg', '.jpeg', '.webp'];
const DOC_EXTS = ['.pdf', '.docx', '.txt', '.md'];

function inferKindFromFile(file: File, activeTab: InputTab): StagedMaterialItem['kind'] {
  const name = file.name.toLowerCase();
  if (AUDIO_EXTS.some((e) => name.endsWith(e))) return 'audio';
  if (IMAGE_EXTS.some((e) => name.endsWith(e))) {
    if (activeTab === 'screenshot') return 'whatsapp_screenshot';
    return 'image';
  }
  return 'document';
}

function statusBadge(st: string): { label: string; cls: string } {
  switch (st) {
    case 'vision_verified':
      return { label: 'OCR + Vision Analysed', cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]' };
    case 'ocr_verified':
      return { label: 'OCR Extracted', cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]' };
    case 'audio_transcribed':
      return { label: 'Audio Transcribed (Whisper)', cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]' };
    case 'url_extracted':
      return { label: 'URL Extracted', cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]' };
    case 'completed':
    case 'analysed':
    case 'analyzed':
      return { label: 'Analysed', cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]' };
    case 'ok':
    case 'extracted':
      return { label: 'Extracted', cls: 'bg-[#EBF9F0] text-[#14532D] border-[#5AC484]' };
    case 'ready':
      return { label: 'Queued for Upload', cls: 'bg-[#EEF2FF] text-[#1E3A8A] border-[#4565EF]/40' };
    case 'extracting':
      return { label: 'Extracting...', cls: 'bg-[#EEF2FF] text-[#1E3A8A] border-[#4565EF]/40' };
    case 'partial_ocr':
    case 'warning':
      return { label: 'Partial / Review Note', cls: 'bg-[#FEF9E7] text-[#78350F] border-[#FFC83D]' };
    default:
      return { label: 'Failed — Not Analysed', cls: 'bg-[#FEF2F2] text-[#991B1B] border-[#FCA5A5]' };
  }
}

export function SupportingMaterialsPanel({
  mode,
  projectId,
  existingSources = [],
  currentUserId,
  currentUserRole = 'freelancer',
  stagedItems = [],
  onStagedChange,
  onProjectSourcesUpdated,
  onRunAnalysis,
  analyzing = false,
  compact = false,
}: SupportingMaterialsPanelProps) {
  const [inputTab, setInputTab] = useState<InputTab>('file');
  const [screenshotSubKind, setScreenshotSubKind] = useState<'whatsapp_screenshot' | 'email_screenshot'>('whatsapp_screenshot');
  const [urlValue, setUrlValue] = useState('');
  const [urlTitle, setUrlTitle] = useState('');
  const [extraTitle, setExtraTitle] = useState('');
  const [extraText, setExtraText] = useState('');
  const [audioConsent, setAudioConsent] = useState(false);
  const [dragOver, setDragOver] = useState(false);

  const [uploading, setUploading] = useState(false);
  const [removingId, setRemovingId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ kind: 'success' | 'error' | 'info'; message: string } | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const acceptForTab =
    inputTab === 'audio'
      ? '.mp3,.wav,.m4a,.ogg,.webm,audio/*'
      : inputTab === 'image' || inputTab === 'screenshot'
      ? '.png,.jpg,.jpeg,.webp,image/*'
      : '.pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.webp,.mp3,.wav,.m4a,.ogg,.webm';

  const handleFilesSelected = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList || []);
    if (files.length === 0) return;
    setFeedback(null);

    for (const file of files) {
      const lower = file.name.toLowerCase();
      const isAudio = AUDIO_EXTS.some((e) => lower.endsWith(e));
      const isAllowed = [...DOC_EXTS, ...IMAGE_EXTS, ...AUDIO_EXTS].some((e) => lower.endsWith(e));
      if (!isAllowed) {
        setFeedback({
          kind: 'error',
          message: `Unsupported file "${file.name}". Supported: PDF, DOCX, TXT, MD, PNG, JPG, JPEG, WEBP, MP3, WAV, M4A, OGG, WEBM.`,
        });
        continue;
      }
      if (isAudio && !audioConsent) {
        setInputTab('audio');
        setFeedback({
          kind: 'error',
          message: `Please confirm recording consent below before uploading audio "${file.name}".`,
        });
        continue;
      }

      const kind =
        inputTab === 'screenshot' && IMAGE_EXTS.some((e) => lower.endsWith(e))
          ? screenshotSubKind
          : inferKindFromFile(file, inputTab);
      const previewUrl =
        IMAGE_EXTS.some((e) => lower.endsWith(e)) || isAudio ? URL.createObjectURL(file) : undefined;

      if (mode === 'project' && projectId) {
        setUploading(true);
        setFeedback({ kind: 'info', message: `Uploading & extracting "${file.name}"...` });
        try {
          const fd = new FormData();
          fd.append('title', file.name);
          fd.append('source_kind', kind);
          fd.append('visibility', 'shared');
          if (isAudio) fd.append('audio_consent', 'true');
          fd.append('file', file);
          const created = await api.addSource(projectId, fd);
          await onProjectSourcesUpdated?.();
          setFeedback({
            kind: 'success',
            message: `Added ${created.source_code} (${created.title}) — status: ${statusBadge(created.extraction_status).label}.`,
          });
        } catch (err) {
          setFeedback({
            kind: 'error',
            message: err instanceof Error ? err.message : `Could not upload "${file.name}".`,
          });
        } finally {
          setUploading(false);
        }
      } else if (mode === 'guest') {
        const tempId = `guest-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
        const pendingItem: StagedMaterialItem = {
          id: tempId,
          kind,
          title: file.name,
          file,
          previewUrl,
          audioConsent: isAudio ? true : undefined,
          status: 'extracting',
        };
        const nextList = [...stagedItems, pendingItem];
        onStagedChange?.(nextList);
        setUploading(true);
        try {
          const fd = new FormData();
          fd.append('title', file.name);
          fd.append('source_kind', kind);
          if (isAudio) fd.append('audio_consent', 'true');
          fd.append('file', file);
          const extracted = await api.extractGuestSource(fd);
          onStagedChange?.(
            nextList.map((it) =>
              it.id === tempId
                ? {
                    ...it,
                    status: extracted.extraction_status === 'warning' || extracted.extraction_status === 'partial_ocr' ? 'warning' : 'extracted',
                    extracted,
                  }
                : it
            )
          );
          setFeedback({
            kind: 'success',
            message: `Extracted "${file.name}" (${statusBadge(extracted.extraction_status).label}) — ready for Guest Analysis.`,
          });
        } catch (err) {
          const msg = err instanceof Error ? err.message : `Failed to extract "${file.name}".`;
          onStagedChange?.(
            nextList.map((it) => (it.id === tempId ? { ...it, status: 'error', error: msg } : it))
          );
          setFeedback({ kind: 'error', message: msg });
        } finally {
          setUploading(false);
        }
      } else {
        // mode === 'staged' (Create New Project — uploaded right after project is created!)
        const item: StagedMaterialItem = {
          id: `stage-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
          kind,
          title: file.name,
          file,
          previewUrl,
          audioConsent: isAudio ? true : undefined,
          status: 'ready',
        };
        onStagedChange?.([...stagedItems, item]);
        setFeedback({ kind: 'success', message: `Attached "${file.name}". It will be extracted & analysed when you create the project.` });
      }
    }
  };

  const handleAddUrl = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanUrl = urlValue.trim();
    if (!cleanUrl) return;
    setFeedback(null);

    if (mode === 'project' && projectId) {
      setUploading(true);
      setFeedback({ kind: 'info', message: `Safely fetching & extracting "${cleanUrl}"...` });
      try {
        const fd = new FormData();
        fd.append('title', urlTitle.trim() || cleanUrl);
        fd.append('source_url', cleanUrl);
        fd.append('source_kind', 'url');
        fd.append('visibility', 'shared');
        const created = await api.addSource(projectId, fd);
        setUrlValue('');
        setUrlTitle('');
        await onProjectSourcesUpdated?.();
        setFeedback({
          kind: 'success',
          message: `Added ${created.source_code} (${created.title}) — URL content extracted safely.`,
        });
      } catch (err) {
        setFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Could not fetch website URL.' });
      } finally {
        setUploading(false);
      }
    } else if (mode === 'guest') {
      const tempId = `guest-url-${Date.now()}`;
      const pending: StagedMaterialItem = {
        id: tempId,
        kind: 'url',
        title: urlTitle.trim() || cleanUrl,
        url: cleanUrl,
        status: 'extracting',
      };
      const nextList = [...stagedItems, pending];
      onStagedChange?.(nextList);
      setUploading(true);
      try {
        const fd = new FormData();
        fd.append('title', urlTitle.trim() || cleanUrl);
        fd.append('source_url', cleanUrl);
        fd.append('source_kind', 'url');
        const extracted = await api.extractGuestSource(fd);
        onStagedChange?.(
          nextList.map((it) => (it.id === tempId ? { ...it, status: 'extracted', extracted } : it))
        );
        setUrlValue('');
        setUrlTitle('');
        setFeedback({ kind: 'success', message: `Extracted content from "${cleanUrl}".` });
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Could not access website URL.';
        onStagedChange?.(nextList.map((it) => (it.id === tempId ? { ...it, status: 'error', error: msg } : it)));
        setFeedback({ kind: 'error', message: msg });
      } finally {
        setUploading(false);
      }
    } else {
      onStagedChange?.([
        ...stagedItems,
        {
          id: `stage-url-${Date.now()}`,
          kind: 'url',
          title: urlTitle.trim() || cleanUrl,
          url: cleanUrl,
          status: 'ready',
        },
      ]);
      setUrlValue('');
      setUrlTitle('');
      setFeedback({ kind: 'success', message: `Attached URL "${cleanUrl}" for SSRF-safe extraction on project creation.` });
    }
  };

  const handleAddText = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = extraText.trim();
    if (!clean) return;
    setFeedback(null);

    if (mode === 'project' && projectId) {
      setUploading(true);
      try {
        const fd = new FormData();
        fd.append('title', extraTitle.trim() || 'Additional Customer Message');
        fd.append('content_text', clean);
        fd.append('source_kind', 'pasted_text');
        fd.append('visibility', 'shared');
        const created = await api.addSource(projectId, fd);
        setExtraTitle('');
        setExtraText('');
        await onProjectSourcesUpdated?.();
        setFeedback({ kind: 'success', message: `Added ${created.source_code}: ${created.title}.` });
      } catch (err) {
        setFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Could not save additional text.' });
      } finally {
        setUploading(false);
      }
    } else if (mode === 'guest') {
      const item: StagedMaterialItem = {
        id: `guest-txt-${Date.now()}`,
        kind: 'pasted_text',
        title: extraTitle.trim() || 'Additional Customer Message',
        text: clean,
        status: 'extracted',
        extracted: {
          title: extraTitle.trim() || 'Additional Customer Message',
          source_type: 'pasted_text',
          extraction_status: 'ok',
          extraction_warnings: [],
          page_count: 1,
          content_text: clean,
        },
      };
      onStagedChange?.([...stagedItems, item]);
      setExtraTitle('');
      setExtraText('');
      setFeedback({ kind: 'success', message: `Added "${item.title}" to guest analysis.` });
    } else {
      onStagedChange?.([
        ...stagedItems,
        {
          id: `stage-txt-${Date.now()}`,
          kind: 'pasted_text',
          title: extraTitle.trim() || 'Additional Customer Message',
          text: clean,
          status: 'ready',
        },
      ]);
      setExtraTitle('');
      setExtraText('');
      setFeedback({ kind: 'success', message: 'Attached additional message.' });
    }
  };

  const handleRemoveProjectSource = async (src: SourceDoc) => {
    if (!projectId) return;
    setRemovingId(src.id);
    setFeedback(null);
    try {
      await api.deleteSource(projectId, src.id);
      await onProjectSourcesUpdated?.();
      setFeedback({ kind: 'success', message: `Removed supporting source ${src.source_code} (${src.title}).` });
    } catch (err) {
      setFeedback({ kind: 'error', message: err instanceof Error ? err.message : 'Could not remove source.' });
    } finally {
      setRemovingId(null);
    }
  };

  const handleRemoveStaged = (idToRemove: string) => {
    const found = stagedItems.find((i) => i.id === idToRemove);
    if (found?.previewUrl) {
      URL.revokeObjectURL(found.previewUrl);
    }
    onStagedChange?.(stagedItems.filter((i) => i.id !== idToRemove));
  };

  const tabButtons: Array<{ id: InputTab; label: string; icon: React.ReactNode }> = [
    { id: 'file', label: 'Add Document', icon: <FileText className="w-3.5 h-3.5" /> },
    { id: 'screenshot', label: 'Upload Screenshot', icon: <Camera className="w-3.5 h-3.5" /> },
    { id: 'image', label: 'Upload Image', icon: <ImageIcon className="w-3.5 h-3.5" /> },
    { id: 'audio', label: 'Upload Audio', icon: <Mic className="w-3.5 h-3.5" /> },
    { id: 'url', label: 'Add URL', icon: <Link2 className="w-3.5 h-3.5" /> },
    { id: 'text', label: 'Add Additional Text', icon: <MessageSquarePlus className="w-3.5 h-3.5" /> },
  ];

  const supportingProjectSources = existingSources.filter((s) => s.source_code !== 'SRC-001' && s.source_type !== 'clarification_answer');

  return (
    <section
      aria-label="Supporting Materials"
      className={`rounded-3xl border border-[#E3E1DC] bg-[#F8F7F2] ${compact ? 'p-4' : 'p-5'} space-y-4`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-bold text-[#171717] flex items-center gap-2">
            <Upload className="w-4 h-4 text-[#4565EF]" />
            Supporting Materials <span className="text-[11px] font-semibold text-[#646464]">(Optional · Multimodal)</span>
          </h3>
          <p className="text-xs text-[#646464] mt-0.5">
            Attach WhatsApp/email screenshots, reference images (OCR + Vision), PDF/DOCX/TXT docs, recorded voice notes (local Whisper), public website links, or extra messages.
          </p>
        </div>
        {mode === 'project' && onRunAnalysis && supportingProjectSources.length > 0 && (
          <button
            type="button"
            disabled={analyzing || uploading}
            onClick={() => void onRunAnalysis()}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#4565EF] hover:bg-[#3251DB] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${analyzing ? 'animate-spin' : ''}`} />
            {analyzing ? 'Updating Analysis...' : 'Analyse All Sources'}
          </button>
        )}
      </div>

      {/* Explicit Multimodal Input Type Selector */}
      <div className="flex flex-wrap gap-1.5">
        {tabButtons.map((t) => (
          <button
            key={t.id}
            type="button"
            onClick={() => {
              setInputTab(t.id);
              setFeedback(null);
            }}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-bold border transition-colors cursor-pointer ${
              inputTab === t.id
                ? 'bg-[#171717] text-white border-[#171717]'
                : 'bg-white text-[#404040] border-[#E3E1DC] hover:border-[#171717]'
            }`}
          >
            {t.icon}
            {t.label}
          </button>
        ))}
      </div>

      {/* Screenshot kind toggle */}
      {inputTab === 'screenshot' && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-semibold text-[#404040]">Screenshot type:</span>
          <button
            type="button"
            onClick={() => setScreenshotSubKind('whatsapp_screenshot')}
            className={`px-3 py-1 rounded-full border font-bold cursor-pointer ${
              screenshotSubKind === 'whatsapp_screenshot'
                ? 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
                : 'bg-white border-[#E3E1DC] text-[#646464]'
            }`}
          >
            WhatsApp Screenshot
          </button>
          <button
            type="button"
            onClick={() => setScreenshotSubKind('email_screenshot')}
            className={`px-3 py-1 rounded-full border font-bold cursor-pointer ${
              screenshotSubKind === 'email_screenshot'
                ? 'bg-[#EEF2FF] border-[#4565EF] text-[#1E3A8A]'
                : 'bg-white border-[#E3E1DC] text-[#646464]'
            }`}
          >
            Email Screenshot
          </button>
        </div>
      )}

      {/* Audio consent confirmation (strict privacy requirement!) */}
      {inputTab === 'audio' && (
        <label className="flex items-start gap-2.5 p-3 rounded-2xl bg-[#FEF9E7] border border-[#FFC83D] text-xs text-[#78350F] cursor-pointer">
          <input
            type="checkbox"
            checked={audioConsent}
            onChange={(e) => setAudioConsent(e.target.checked)}
            className="mt-0.5 rounded border-[#78350F]"
          />
          <span>
            <strong>Recording Consent Required:</strong> I confirm that all speakers consented to uploading and transcribing this audio recording locally via Whisper to extract project requirements (no voice/video calling).
          </span>
        </label>
      )}

      {/* File / Screenshot / Image / Audio Dropzone */}
      {(inputTab === 'file' || inputTab === 'screenshot' || inputTab === 'image' || inputTab === 'audio') && (
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            if (e.dataTransfer.files?.length) {
              void handleFilesSelected(e.dataTransfer.files);
            }
          }}
          className={`rounded-2xl border-2 border-dashed p-5 text-center transition-colors ${
            dragOver ? 'border-[#4565EF] bg-[#EEF2FF]' : 'border-[#D4D2CB] bg-white hover:border-[#171717]'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept={acceptForTab}
            onChange={(e) => {
              if (e.target.files?.length) {
                void handleFilesSelected(e.target.files);
                e.target.value = '';
              }
            }}
            className="hidden"
          />
          <div className="space-y-2">
            <div className="text-xs font-bold text-[#171717]">
              {uploading ? (
                <span className="inline-flex items-center gap-2 text-[#4565EF]">
                  <Loader2 className="w-4 h-4 animate-spin" /> Processing uploaded file...
                </span>
              ) : (
                <>Drag &amp; drop files here, or browse from your device</>
              )}
            </div>
            <p className="text-[11px] text-[#646464]">
              {inputTab === 'audio'
                ? 'Supported audio: MP3, WAV, M4A, OGG, WEBM (up to 25 MB · transcribed locally with timestamps)'
                : inputTab === 'image' || inputTab === 'screenshot'
                ? 'Supported images: PNG, JPG, JPEG, WEBP (up to 10 MB · RapidOCR + Vision model)'
                : 'Supported files: PDF, DOCX, TXT, MD, PNG, JPG, JPEG, WEBP, MP3, WAV, M4A'}
            </p>
            <button
              type="button"
              disabled={uploading}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
            >
              <Upload className="w-3.5 h-3.5" />
              Browse Files
            </button>
          </div>
        </div>
      )}

      {/* Website / Reference URL Input */}
      {inputTab === 'url' && (
        <div className="bg-white rounded-2xl border border-[#E3E1DC] p-4 space-y-2.5">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              type="url"
              value={urlValue}
              onChange={(e) => setUrlValue(e.target.value)}
              placeholder="https://example.com/reference-page"
              className="sm:col-span-2 rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3 py-2 text-sm"
            />
            <input
              type="text"
              value={urlTitle}
              onChange={(e) => setUrlTitle(e.target.value)}
              placeholder="Label (optional)"
              className="rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3 py-2 text-sm"
            />
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] text-[#646464]">
              Public http/https URLs only (SSRF-protected; private/local URLs blocked).
            </span>
            <button
              type="button"
              disabled={uploading || !urlValue.trim()}
              onClick={handleAddUrl}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#4565EF] hover:bg-[#3251DB] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
            >
              {uploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Link2 className="w-3.5 h-3.5" />}
              Fetch &amp; Add URL
            </button>
          </div>
        </div>
      )}

      {/* Additional Pasted Customer Message */}
      {inputTab === 'text' && (
        <div className="bg-white rounded-2xl border border-[#E3E1DC] p-4 space-y-2.5">
          <input
            type="text"
            value={extraTitle}
            onChange={(e) => setExtraTitle(e.target.value)}
            placeholder="Label (e.g. Follow-up WhatsApp message or email)"
            className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white px-3 py-2 text-sm"
          />
          <textarea
            rows={3}
            value={extraText}
            onChange={(e) => setExtraText(e.target.value)}
            placeholder="Paste an additional customer message, revision note, or specification..."
            className="w-full rounded-xl border border-[#E3E1DC] bg-[#F8F7F2] focus:bg-white p-3 text-sm"
          />
          <div className="flex justify-end">
            <button
              type="button"
              disabled={uploading || !extraText.trim()}
              onClick={handleAddText}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-full bg-[#171717] hover:bg-[#4565EF] disabled:opacity-50 text-white text-xs font-bold cursor-pointer"
            >
              <MessageSquarePlus className="w-3.5 h-3.5" />
              Add Supporting Text
            </button>
          </div>
        </div>
      )}

      {/* Inline Feedback Banner */}
      {feedback && (
        <div
          role={feedback.kind === 'error' ? 'alert' : 'status'}
          className={`p-3 rounded-2xl border text-xs font-semibold flex items-center gap-2 ${
            feedback.kind === 'error'
              ? 'bg-[#FEF2F2] border-[#FCA5A5] text-[#991B1B]'
              : feedback.kind === 'success'
              ? 'bg-[#EBF9F0] border-[#5AC484] text-[#14532D]'
              : 'bg-[#EEF2FF] border-[#4565EF]/40 text-[#1E3A8A]'
          }`}
        >
          {feedback.kind === 'error' ? (
            <AlertTriangle className="w-4 h-4 shrink-0" />
          ) : feedback.kind === 'success' ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <Loader2 className="w-4 h-4 animate-spin shrink-0" />
          )}
          <span>{feedback.message}</span>
        </div>
      )}

      {/* Staged / Guest Uploaded Material Previews */}
      {mode !== 'project' && stagedItems.length > 0 && (
        <div className="space-y-2">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[#646464]">
            Attached Supporting Materials ({stagedItems.length})
          </div>
          {stagedItems.map((item) => {
            const badge = statusBadge(item.extracted?.extraction_status || item.status);
            return (
              <div key={item.id} className="p-3 rounded-2xl bg-white border border-[#E3E1DC] flex flex-wrap items-start justify-between gap-3 text-xs">
                <div className="flex items-start gap-3 min-w-[200px] flex-1">
                  {item.previewUrl && item.kind !== 'audio' && (
                    <img
                      src={item.previewUrl}
                      alt={item.title}
                      className="w-12 h-12 rounded-xl object-cover border border-[#E3E1DC] shrink-0"
                    />
                  )}
                  <div className="space-y-1 flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-bold text-[#171717] truncate">{item.title}</span>
                      <span className={`px-2 py-0.5 rounded-full border text-[10px] font-bold ${badge.cls}`}>
                        {badge.label}
                      </span>
                    </div>
                    {item.previewUrl && item.kind === 'audio' && (
                      <audio controls src={item.previewUrl} className="h-8 w-full max-w-xs" />
                    )}
                    {item.extracted?.content_text && (
                      <p className="text-[11px] text-[#404040] line-clamp-2 whitespace-pre-wrap">
                        {item.extracted.content_text.slice(0, 220)}
                      </p>
                    )}
                    {item.extracted?.extraction_warnings && item.extracted.extraction_warnings.length > 0 && (
                      <p className="text-[11px] text-[#78350F]">{item.extracted.extraction_warnings[0]}</p>
                    )}
                    {item.error && <p className="text-[11px] text-[#991B1B] font-semibold">{item.error}</p>}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => handleRemoveStaged(item.id)}
                  aria-label={`Remove ${item.title}`}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#FEF2F2] border border-[#FCA5A5] text-[#991B1B] text-[11px] font-bold cursor-pointer"
                >
                  <Trash2 className="w-3 h-3" /> Remove
                </button>
              </div>
            );
          })}
        </div>
      )}

      {/* Existing Persisted Project Supporting Sources (with Removal Control) */}
      {mode === 'project' && existingSources.length > 0 && (
        <div className="space-y-2.5 pt-2 border-t border-[#E3E1DC]">
          <div className="text-[11px] font-bold uppercase tracking-wider text-[#646464]">
            Project Sources ({existingSources.length})
          </div>
          {existingSources.map((s) => {
            const badge = statusBadge(s.extraction_status);
            const canRemove =
              s.source_code !== 'SRC-001' &&
              s.source_type !== 'clarification_answer' &&
              (currentUserRole === 'freelancer' || (currentUserId && s.uploaded_by_id === currentUserId));
            return (
              <div key={s.id} className="p-4 rounded-2xl bg-white border border-[#E3E1DC] space-y-2 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-bold text-[#4565EF]">{s.source_code}</span>
                    <span className="font-bold text-[#171717]">{s.title}</span>
                    <span className="px-2 py-0.5 rounded-full bg-[#F8F7F2] border border-[#E3E1DC] text-[10px] font-semibold text-[#646464]">
                      {s.source_type.replace(/_/g, ' ')}
                    </span>
                    <span className={`px-2 py-0.5 rounded-full border text-[10px] font-bold ${badge.cls}`}>
                      {badge.label}
                    </span>
                    {s.page_count > 1 && (
                      <span className="text-[10px] text-[#646464]">{s.page_count} pages</span>
                    )}
                  </div>
                  {canRemove && (
                    <button
                      type="button"
                      disabled={removingId === s.id}
                      onClick={() => handleRemoveProjectSource(s)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#FEF2F2] border border-[#FCA5A5] text-[#991B1B] text-[11px] font-bold disabled:opacity-50 cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" />
                      {removingId === s.id ? 'Removing...' : 'Remove'}
                    </button>
                  )}
                </div>
                <p className="text-xs text-[#404040] whitespace-pre-wrap leading-relaxed max-h-40 overflow-y-auto bg-[#F8F7F2] p-3 rounded-xl border border-[#E3E1DC]">
                  {s.content_text}
                </p>
                {s.extraction_warnings && s.extraction_warnings.length > 0 && (
                  <div className="p-2.5 rounded-xl bg-[#FEF9E7] border border-[#FFC83D] text-[11px] text-[#78350F]">
                    <strong>Extraction note:</strong> {s.extraction_warnings.join(' ')}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
