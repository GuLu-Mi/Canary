import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";

export interface SearchSelectOption {
  value: string;
  title: string;
  meta?: string;
  triggerLabel?: string;
}

export function SearchSelect({
  id,
  value,
  placeholder,
  options,
  onChange,
  disabled = false,
  locked = false,
  searchValue,
  searchPlaceholder,
  statusText,
  onSearchChange,
}: {
  id: string;
  value: string;
  placeholder: string;
  options: SearchSelectOption[];
  onChange: (value: string) => void;
  disabled?: boolean;
  locked?: boolean;
  searchValue?: string;
  searchPlaceholder?: string;
  statusText?: string;
  onSearchChange?: (value: string) => void;
}) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const selected = useMemo(() => options.find((option) => option.value === value) ?? null, [options, value]);
  const [activeIndex, setActiveIndex] = useState(0);
  const selectableCount = options.length;
  const listboxId = `${id}-options`;

  useEffect(() => {
    if (!open) return undefined;
    const selectedIndex = options.findIndex((option) => option.value === value);
    setActiveIndex(selectedIndex >= 0 ? selectedIndex : 0);
    const onDocumentClick = (event: MouseEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("click", onDocumentClick);
    return () => document.removeEventListener("click", onDocumentClick);
  }, [open, options, value]);

  const lockAttrs = locked
    ? {
        "data-collection-locked": "true",
        "aria-disabled": true,
      }
    : {};

  const selectActive = () => {
    const option = options[activeIndex] ?? options[0];
    if (!option) return;
    onChange(option.value);
    setOpen(false);
  };

  const moveActive = (offset: number) => {
    if (!selectableCount) return;
    setActiveIndex((current) => (current + offset + selectableCount) % selectableCount);
  };

  const handleTriggerKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === "Escape" && open) {
      event.preventDefault();
      setOpen(false);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        setActiveIndex(event.key === "ArrowUp" && selectableCount ? selectableCount - 1 : 0);
        return;
      }
      moveActive(event.key === "ArrowDown" ? 1 : -1);
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        return;
      }
      selectActive();
    }
  };

  const handleSearchKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      setOpen(false);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      moveActive(event.key === "ArrowDown" ? 1 : -1);
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      selectActive();
    }
  };

  const triggerLabel = selected?.triggerLabel ?? selected?.title ?? placeholder;

  return (
    <div id={`${id}-combobox`} ref={rootRef} className={`search-select${open ? " open" : ""}`}>
      <button
        id={`${id}-trigger`}
        type="button"
        className={`search-select-trigger${selected ? "" : " is-placeholder"}${locked ? " interaction-locked" : ""}`}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listboxId}
        disabled={disabled}
        title={selected ? selected.title : placeholder}
        onClick={() => setOpen((current) => !current)}
        onKeyDown={handleTriggerKeyDown}
        {...lockAttrs}
      >
        <span id={`${id}-trigger-text`} className="search-select-trigger-label">
          {triggerLabel}
        </span>
        <span className="search-select-caret" aria-hidden="true">
          ▾
        </span>
      </button>
      <div id={`${id}-panel`} className="search-select-panel" hidden={!open}>
        {onSearchChange && (
          <input
            id={`${id}-search`}
            type="text"
            className="search-select-input"
            placeholder={searchPlaceholder}
            autoComplete="off"
            value={searchValue ?? ""}
            onChange={(event) => onSearchChange(event.target.value)}
            onKeyDown={handleSearchKeyDown}
          />
        )}
        <div id={listboxId} className="search-select-options" role="listbox">
          {options.map((option, index) => {
            const selectedOption = option.value === value;
            return (
              <button
                key={`${option.value}-${option.title}`}
                type="button"
                className={`search-select-option${selectedOption ? " selected" : ""}${index === activeIndex ? " active" : ""}`}
                role="option"
                aria-selected={selectedOption}
                title={option.title}
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => {
                  onChange(option.value);
                  setOpen(false);
                }}
              >
                <span className="title">{option.title}</span>
                {option.meta ? <span className="meta">{option.meta}</span> : null}
              </button>
            );
          })}
          {statusText ? <div className="search-select-empty">{statusText}</div> : null}
        </div>
      </div>
      <input id={`${id}-select`} type="hidden" value={value} readOnly />
    </div>
  );
}
