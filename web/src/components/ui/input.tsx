import * as React from 'react';
import { cn } from '../../lib/utils';

export type InputProps = React.InputHTMLAttributes<HTMLInputElement>;

const Input = React.forwardRef<HTMLInputElement, InputProps>(
  ({ className, type, ...props }, ref) => {
    const isTemporal =
      type === 'date' ||
      type === 'datetime-local' ||
      type === 'month' ||
      type === 'time';
    return (
      <input
        type={type}
        className={cn(
          'flex h-10 w-full min-w-0 max-w-full items-center appearance-none rounded-xl border border-slate-300/90 dark:border-[#3A352C] bg-white dark:bg-slate-900 px-3.5 py-2 text-sm leading-5 text-slate-900 dark:text-slate-100 placeholder:text-[#6B665D] dark:placeholder:text-[#9E988C] transition-[border-color,box-shadow,background-color,color] duration-200 file:border-0 file:bg-transparent file:text-sm file:font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus-ring/80 focus-visible:ring-offset-1 focus-visible:ring-offset-background focus-visible:border-primary disabled:cursor-not-allowed disabled:opacity-50',
          isTemporal &&
            'text-left [&::-webkit-date-and-time-value]:text-left dark:[color-scheme:dark]',
          className
        )}
        ref={ref}
        {...props}
      />
    );
  }
);
Input.displayName = 'Input';

export { Input };
