import * as React from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { cva, type VariantProps } from 'class-variance-authority';
import { useTranslation } from 'react-i18next';
import { X } from 'lucide-react';
import { cn } from '../../lib/utils';
import { useExitPresence, type ExitPresencePhase } from '@/hooks/useExitPresence';

const SheetPresenceContext = React.createContext<{ phase: ExitPresencePhase }>({
  phase: 'open',
});

function Sheet({
  open,
  ...props
}: React.ComponentPropsWithoutRef<typeof DialogPrimitive.Root>) {
  const isControlled = open !== undefined;
  const { mounted, phase } = useExitPresence(Boolean(open), 150);

  return (
    <SheetPresenceContext.Provider value={{ phase: isControlled ? phase : 'open' }}>
      <DialogPrimitive.Root
        open={isControlled ? mounted : undefined}
        {...props}
      />
    </SheetPresenceContext.Provider>
  );
}

const SheetTrigger = DialogPrimitive.Trigger;
const SheetClose = DialogPrimitive.Close;
const SheetPortal = DialogPrimitive.Portal;

const SheetOverlay = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Overlay>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Overlay>
>(({ className, ...props }, ref) => {
  const { phase } = React.useContext(SheetPresenceContext);
  const isClosing = phase === 'closing';
  return (
    <DialogPrimitive.Overlay
      data-phase={phase}
      className={cn(
        'fixed inset-0 z-50 bg-black/40 backdrop-blur-sm data-[state=open]:animate-dialog-overlay-in data-[state=closed]:animate-dialog-overlay-out motion-reduce:animate-none',
        isClosing && 'animate-dialog-overlay-out pointer-events-none',
        className
      )}
      {...props}
      ref={ref}
    />
  );
});
SheetOverlay.displayName = DialogPrimitive.Overlay.displayName;

const sheetVariants = cva(
  'fixed z-50 gap-4 bg-white dark:bg-slate-900 shadow-2xl motion-reduce:animate-none',
  {
    variants: {
      side: {
        top: 'inset-x-0 top-0 border-b border-slate-200 dark:border-slate-800 data-[state=open]:animate-sheet-in-top data-[state=closed]:animate-sheet-out-top',
        bottom:
          'inset-x-0 bottom-0 border-t border-slate-200 dark:border-slate-800 data-[state=open]:animate-sheet-in-bottom data-[state=closed]:animate-sheet-out-bottom',
        left: 'inset-y-0 left-0 h-full w-3/4 border-r border-slate-200 dark:border-slate-800 sm:max-w-sm data-[state=open]:animate-sheet-in-left data-[state=closed]:animate-sheet-out-left',
        right:
          'inset-y-0 right-0 h-full w-full border-l border-slate-200 dark:border-slate-800 sm:max-w-lg data-[state=open]:animate-sheet-in-right data-[state=closed]:animate-sheet-out-right',
      },
    },
    defaultVariants: {
      side: 'right',
    },
  }
);

const SHEET_CLOSING_CLASS: Record<'top' | 'bottom' | 'left' | 'right', string> = {
  top: 'animate-sheet-out-top pointer-events-none',
  bottom: 'animate-sheet-out-bottom pointer-events-none',
  left: 'animate-sheet-out-left pointer-events-none',
  right: 'animate-sheet-out-right pointer-events-none',
};

interface SheetContentProps
  extends React.ComponentPropsWithoutRef<typeof DialogPrimitive.Content>,
    VariantProps<typeof sheetVariants> {
  hideCloseButton?: boolean;
}

/**
 * Inner content mounted strictly inside `<SheetPortal>` so trigger focus is
 * captured freshly on every open cycle and restored cleanly on every close
 * cycle (including controlled `open={false}` -> `true` -> `false` toggles) ([A11Y-03]).
 */
const SheetContentBody = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  SheetContentProps
>(
  (
    {
      side = 'right',
      className,
      children,
      hideCloseButton = false,
      'aria-modal': ariaModal,
      onCloseAutoFocus,
      ...props
    },
    ref,
  ) => {
    const { t, i18n } = useTranslation();
    const isVi = Boolean(
      (i18n.resolvedLanguage || i18n.language || '').toLowerCase().startsWith('vi'),
    );
    const closeLabel = t('common.close', isVi ? 'Đóng' : 'Close');
    const { phase } = React.useContext(SheetPresenceContext);
    const isClosing = phase === 'closing';
    const resolvedSide = side ?? 'right';

    const hasCapturedFocusRef = React.useRef(false);
    const previouslyFocusedRef = React.useRef<HTMLElement | null>(null);
    if (!hasCapturedFocusRef.current) {
      hasCapturedFocusRef.current = true;
      if (typeof document !== 'undefined') {
        const active = document.activeElement as HTMLElement | null;
        if (
          active &&
          active !== document.body &&
          active !== document.documentElement
        ) {
          previouslyFocusedRef.current = active;
        }
      }
    }

    React.useEffect(() => {
      return () => {
        const target = previouslyFocusedRef.current;
        if (
          target &&
          target.isConnected &&
          typeof target.focus === 'function' &&
          (document.activeElement === document.body ||
            document.activeElement === document.documentElement ||
            document.activeElement === null)
        ) {
          target.focus({ preventScroll: true });
        }
      };
    }, []);

    const handleCloseAutoFocus = (event: Event) => {
      onCloseAutoFocus?.(event);
      if (event.defaultPrevented) return;
      const target = previouslyFocusedRef.current;
      if (target && target.isConnected && typeof target.focus === 'function') {
        event.preventDefault();
        target.focus({ preventScroll: true });
      }
    };

    return (
      <DialogPrimitive.Content
        ref={ref}
        aria-modal={ariaModal ?? true}
        data-phase={phase}
        onCloseAutoFocus={handleCloseAutoFocus}
        className={cn(
          sheetVariants({ side: resolvedSide }),
          isClosing && SHEET_CLOSING_CLASS[resolvedSide],
          className,
        )}
        {...props}
      >
        {children}
        {!hideCloseButton && (
          <DialogPrimitive.Close className="absolute right-4 top-4 rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-600 dark:hover:text-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background">
            <X className="h-4 w-4" />
            <span className="sr-only">{closeLabel}</span>
          </DialogPrimitive.Close>
        )}
      </DialogPrimitive.Content>
    );
  },
);
SheetContentBody.displayName = 'SheetContentBody';

const SheetContent = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  SheetContentProps
>((props, ref) => (
  <SheetPortal>
    <SheetOverlay />
    <SheetContentBody ref={ref} {...props} />
  </SheetPortal>
));
SheetContent.displayName = DialogPrimitive.Content.displayName;

const SheetHeader = ({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn('flex flex-col space-y-1.5 text-left', className)}
    {...props}
  />
);
SheetHeader.displayName = 'SheetHeader';

const SheetFooter = ({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn(
      'flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2',
      className
    )}
    {...props}
  />
);
SheetFooter.displayName = 'SheetFooter';

const SheetTitle = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Title>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Title>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Title
    ref={ref}
    className={cn(
      'font-display text-lg font-semibold text-slate-900 dark:text-slate-100',
      className
    )}
    {...props}
  />
));
SheetTitle.displayName = DialogPrimitive.Title.displayName;

const SheetDescription = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Description>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Description>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Description
    ref={ref}
    className={cn('text-sm text-slate-500 dark:text-slate-400', className)}
    {...props}
  />
));
SheetDescription.displayName = DialogPrimitive.Description.displayName;

export {
  Sheet,
  SheetPortal,
  SheetOverlay,
  SheetTrigger,
  SheetClose,
  SheetContent,
  SheetHeader,
  SheetFooter,
  SheetTitle,
  SheetDescription,
};
