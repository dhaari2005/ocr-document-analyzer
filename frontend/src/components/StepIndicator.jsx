import { Check } from 'lucide-react';

const STEPS = [
  { id: 'raw', label: 'OCR Raw Text', sub: 'Plain text input' },
  { id: 'clean', label: 'Cleaning', sub: 'Dataset noise removal' },
  { id: 'ai', label: 'Gemini AI', sub: 'Internal JSON processing' },
  { id: 'output', label: 'Readable Text', sub: 'Copy or download .txt' },
];

export default function StepIndicator({
  hasRawText,
  hasCleanedText,
  isCleaning,
  isGeneratingAi,
  hasReadableOutput,
}) {
  const getStatus = (index) => {
    if (index === 0) return hasRawText ? 'completed' : 'active';
    if (index === 1) {
      if (isCleaning) return 'active';
      if (hasCleanedText) return 'completed';
      return hasRawText ? 'active' : 'pending';
    }
    if (index === 2) {
      if (isGeneratingAi) return 'active';
      if (hasReadableOutput) return 'completed';
      return hasCleanedText ? 'active' : 'pending';
    }
    if (index === 3) {
      return hasReadableOutput ? 'completed' : 'pending';
    }
    return 'pending';
  };

  return (
    <nav
      className="stepper"
      style={{ gridTemplateColumns: 'repeat(4, minmax(0, 1fr))' }}
      aria-label="Processing workflow"
    >
      {STEPS.map((step, index) => {
        const status = getStatus(index);
        return (
          <div key={step.id} className={`step-item ${status}`}>
            <span className="step-index">
              {status === 'completed' ? <Check size={14} strokeWidth={2.5} /> : index + 1}
            </span>
            <div className="step-meta">
              <div className="step-label">{step.label}</div>
              <div className="step-sub">{step.sub}</div>
            </div>
          </div>
        );
      })}
    </nav>
  );
}
