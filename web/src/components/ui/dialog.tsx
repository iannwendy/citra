import * as React from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { useTranslation } from 'react-i18next';
import { X } from 'lucide-react';
import { cn } from '../../lib/utils';

const Dialog = DialogPrimitive.Root;
const DialogTrigger = DialogPrimitive.Trigger;
const DialogPortal = DialogPrimitive.Portal;
const DialogClose = DialogPrimitive.Close;

const DialogOverlay = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Overlay>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Overlay>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Overlay
    ref={ref}
    className={cn(
      'fixed inset-0 z-50 bg-black/50 backdrop-blur-sm data-[state=open]:animate-dialog-overlay-in data-[state=closed]:animate-dialog-overlay-out motion-reduce:animate-none',
      className
    )}
    {...props}
  />
));
DialogOverlay.displayName = DialogPrimitive.Overlay.displayName;

type DialogContentProps = React.ComponentPropsWithoutRef<
  typeof DialogPrimitive.Content
> & {
  hideCloseButton?: boolean;
  overlayClassName?: string;
};

/**
 * Inner content mounted strictly inside `<DialogPortal>` so trigger focus is
 * captured freshly on every open cycle and restored cleanly on every close
 * cycle (including controlled `open={false}` -> `true` -> `false` toggles) ([A11Y-03]).
 */
const DialogContentBody = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  Omit<DialogContentProps, 'overlayClassName'>
>(
  (
    {
      className,
      children,
      hideCloseButton = false,
      onCloseAutoFocus,
      'aria-modal': ariaModal,
      ...props
    },
    ref,
  ) => {
    const { t, i18n } = useTranslation();
    const isVi = Boolean(
      (i18n.resolvedLanguage || i18n.language || '').toLowerCase().startsWith('vi'),
    );
    const closeLabel = t('common.close', isVi ? 'Đóng' : 'Close');

    // Capture trigger focus once when the portal opens, before Radix shifts focus inside ([A11Y-03])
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
        onCloseAutoFocus={handleCloseAutoFocus}
        className={cn(
          'fixed left-[50%] top-[50%] z-50 grid w-[calc(100vw-2rem)] sm:w-full max-w-lg max-h-[90dvh] overflow-y-auto translate-x-[-50%] translate-y-[-50%] gap-4 rounded-2xl border border-slate-200 dark:border-[#332F26] bg-white dark:bg-slate-900 p-4 sm:p-6 shadow-xl data-[state=open]:animate-dialog-content-in data-[state=closed]:animate-dialog-content-out motion-reduce:animate-none',
          className
        )}
        {...props}
      >
        {children}
        {!hideCloseButton && (
          <DialogPrimitive.Close className="absolute right-4 top-4 rounded-lg p-1.5 text-slate-400 opacity-75 transition-opacity hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-600 dark:hover:text-slate-200 hover:opacity-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring focus-visible:ring-offset-1 focus-visible:ring-offset-background disabled:pointer-events-none">
            <X className="h-4 w-4" />
            <span className="sr-only">{closeLabel}</span>
          </DialogPrimitive.Close>
        )}
      </DialogPrimitive.Content>
    );
  },
);
DialogContentBody.displayName = 'DialogContentBody';

const DialogContent = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  DialogContentProps
>(({ overlayClassName, ...props }, ref) => (
  <DialogPortal>
    <DialogOverlay className={overlayClassName} />
    <DialogContentBody ref={ref} {...props} />
  </DialogPortal>
));
DialogContent.displayName = DialogPrimitive.Content.displayName;

const DialogHeader = ({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn(
      'flex flex-col space-y-1.5 text-center sm:text-left',
      className
    )}
    {...props}
  />
);
DialogHeader.displayName = 'DialogHeader';

const DialogFooter = ({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn(
      'flex flex-col-reverse sm:flex-row sm:justify-end sm:space-x-2 gap-2',
      className
    )}
    {...props}
  />
);
DialogFooter.displayName = 'DialogFooter';

const DialogTitle = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Title>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Title>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Title
    ref={ref}
    className={cn(
      'font-display text-lg font-semibold leading-snug tracking-tight text-slate-900 dark:text-slate-100',
      className
    )}
    {...props}
  />
));
DialogTitle.displayName = DialogPrimitive.Title.displayName;

const DialogDescription = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Description>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Description>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Description
    ref={ref}
    className={cn('text-sm text-slate-500 dark:text-slate-400', className)}
    {...props}
  />
));
DialogDescription.displayName = DialogPrimitive.Description.displayName;

export {
  Dialog,
  DialogPortal,
  DialogOverlay,
  DialogClose,
  DialogTrigger,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
};
