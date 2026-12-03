import * as React from 'react';
import * as DialogPrimitive from '@radix-ui/react-dialog';
import { cn } from '../../lib/utils';
import { buttonVariants } from './button';
import { useExitPresence, type ExitPresencePhase } from '@/hooks/useExitPresence';

const AlertDialogPresenceContext = React.createContext<{ phase: ExitPresencePhase }>({
  phase: 'open',
});

function AlertDialog({
  open,
  ...props
}: React.ComponentPropsWithoutRef<typeof DialogPrimitive.Root>) {
  const isControlled = open !== undefined;
  const { mounted, phase } = useExitPresence(Boolean(open), 150);

  return (
    <AlertDialogPresenceContext.Provider
      value={{ phase: isControlled ? phase : 'open' }}
    >
      <DialogPrimitive.Root
        open={isControlled ? mounted : undefined}
        {...props}
      />
    </AlertDialogPresenceContext.Provider>
  );
}

const AlertDialogTrigger = DialogPrimitive.Trigger;
const AlertDialogPortal = DialogPrimitive.Portal;

const AlertDialogOverlay = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Overlay>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Overlay>
>(({ className, ...props }, ref) => {
  const { phase } = React.useContext(AlertDialogPresenceContext);
  const isClosing = phase === 'closing';
  return (
    <DialogPrimitive.Overlay
      data-phase={phase}
      className={cn(
        'fixed inset-0 z-50 bg-black/50 backdrop-blur-sm data-[state=open]:animate-dialog-overlay-in data-[state=closed]:animate-dialog-overlay-out motion-reduce:animate-none',
        isClosing && 'animate-dialog-overlay-out pointer-events-none',
        className
      )}
      {...props}
      ref={ref}
    />
  );
});
AlertDialogOverlay.displayName = DialogPrimitive.Overlay.displayName;

/**
 * Inner content mounted strictly inside `<AlertDialogPortal>` so trigger focus
 * is captured freshly on every open cycle and restored cleanly on every close
 * cycle (including controlled `open={false}` -> `true` -> `false` toggles) ([A11Y-03]).
 */
const AlertDialogContentBody = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Content>
>(({ className, 'aria-modal': ariaModal, onCloseAutoFocus, ...props }, ref) => {
  const { phase } = React.useContext(AlertDialogPresenceContext);
  const isClosing = phase === 'closing';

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
      role="alertdialog"
      aria-modal={ariaModal ?? true}
      data-phase={phase}
      onCloseAutoFocus={handleCloseAutoFocus}
      className={cn(
        'fixed left-[50%] top-[50%] z-50 grid w-[calc(100vw-2rem)] sm:w-full max-w-md translate-x-[-50%] translate-y-[-50%] gap-4 rounded-2xl border border-slate-200 dark:border-[#332F26] bg-white dark:bg-slate-900 p-6 shadow-xl data-[state=open]:animate-dialog-content-in data-[state=closed]:animate-dialog-content-out motion-reduce:animate-none',
        isClosing && 'animate-dialog-content-out pointer-events-none',
        className
      )}
      {...props}
    />
  );
});
AlertDialogContentBody.displayName = 'AlertDialogContentBody';

const AlertDialogContent = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Content>
>((props, ref) => (
  <AlertDialogPortal>
    <AlertDialogOverlay />
    <AlertDialogContentBody ref={ref} {...props} />
  </AlertDialogPortal>
));
AlertDialogContent.displayName = DialogPrimitive.Content.displayName;

const AlertDialogHeader = ({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) => (
  <div
    className={cn('flex flex-col space-y-2 text-center sm:text-left', className)}
    {...props}
  />
);
AlertDialogHeader.displayName = 'AlertDialogHeader';

const AlertDialogFooter = ({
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
AlertDialogFooter.displayName = 'AlertDialogFooter';

const AlertDialogTitle = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Title>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Title>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Title
    ref={ref}
    className={cn('font-display text-lg font-semibold leading-snug text-slate-900 dark:text-slate-100', className)}
    {...props}
  />
));
AlertDialogTitle.displayName = 'AlertDialogTitle';

const AlertDialogDescription = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Description>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Description>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Description
    ref={ref}
    className={cn('text-sm text-slate-500 dark:text-slate-400', className)}
    {...props}
  />
));
AlertDialogDescription.displayName = 'AlertDialogDescription';

const AlertDialogAction = React.forwardRef<
  HTMLButtonElement,
  React.ButtonHTMLAttributes<HTMLButtonElement>
>(({ className, ...props }, ref) => (
  <button
    ref={ref}
    className={cn(buttonVariants(), className)}
    {...props}
  />
));
AlertDialogAction.displayName = 'AlertDialogAction';

const AlertDialogCancel = React.forwardRef<
  React.ElementRef<typeof DialogPrimitive.Close>,
  React.ComponentPropsWithoutRef<typeof DialogPrimitive.Close>
>(({ className, ...props }, ref) => (
  <DialogPrimitive.Close
    ref={ref}
    className={cn(buttonVariants({ variant: 'outline' }), className)}
    {...props}
  />
));
AlertDialogCancel.displayName = 'AlertDialogCancel';

export {
  AlertDialog,
  AlertDialogPortal,
  AlertDialogOverlay,
  AlertDialogTrigger,
  AlertDialogContent,
  AlertDialogHeader,
  AlertDialogFooter,
  AlertDialogTitle,
  AlertDialogDescription,
  AlertDialogAction,
  AlertDialogCancel,
};
