import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import CalendarPickerField from './CalendarPickerField';

afterEach(()=>{cleanup();vi.restoreAllMocks()});

describe('calendar date field',()=>{
  it('opens the native calendar picker from the calendar button',()=>{
    render(<CalendarPickerField id="due" name="due_date" label="Due date"/>);
    const input=screen.getByLabelText('Due date') as HTMLInputElement;
    const showPicker=vi.fn();
    Object.defineProperty(input,'showPicker',{value:showPicker,configurable:true});
    fireEvent.click(screen.getByRole('button',{name:'Choose due date from calendar'}));
    expect(showPicker).toHaveBeenCalledOnce();
  });
});
