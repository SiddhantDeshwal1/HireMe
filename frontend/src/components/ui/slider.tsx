"use client"

import * as React from "react"
import { Slider as SliderPrimitive } from "@base-ui/react/slider"
import { cn } from "cn"

interface SliderProps<Value extends number | readonly number[] = number | readonly number[]>
  extends SliderPrimitive.Root.Props<Value> {
  thumbLabels?: string[]
}

function Slider<Value extends number | readonly number[] = number | readonly number[]>({
  className,
  defaultValue,
  value,
  min = 0,
  max = 100,
  thumbCollisionBehavior = "push",
  thumbLabels,
  ...props
}: SliderProps<Value>) {
  const _values = React.useMemo(() => {
    if (Array.isArray(value)) {
      return value
    }
    if (typeof value === "number") {
      return [value]
    }
    if (Array.isArray(defaultValue)) {
      return defaultValue
    }
    if (typeof defaultValue === "number") {
      return [defaultValue]
    }
    return [min]
  }, [value, defaultValue, min])

  const getThumbLabel = (index: number) => {
    if (thumbLabels && thumbLabels[index]) {
      return thumbLabels[index]
    }
    if (_values.length === 1) {
      return "Value"
    }
    if (_values.length === 2) {
      return index === 0 ? "Minimum" : "Maximum"
    }
    return `Thumb ${index + 1}`
  }

  return (
    <SliderPrimitive.Root
      className={cn("data-horizontal:w-full data-vertical:h-full", className)}
      data-slot="slider"
      defaultValue={defaultValue}
      value={value}
      min={min}
      max={max}
      thumbAlignment="edge"
      thumbCollisionBehavior={thumbCollisionBehavior}
      {...props}
    >
      <SliderPrimitive.Control className="relative flex w-full touch-none items-center select-none data-disabled:opacity-50 data-vertical:h-full data-vertical:min-h-40 data-vertical:w-auto data-vertical:flex-col">
        <SliderPrimitive.Track
          data-slot="slider-track"
          className="relative grow overflow-hidden rounded-full bg-muted select-none data-horizontal:h-1.5 data-horizontal:w-full data-vertical:h-full data-vertical:w-1.5"
        >
          <SliderPrimitive.Indicator
            data-slot="slider-range"
            className="bg-primary select-none data-horizontal:h-full data-vertical:w-full"
          />
        </SliderPrimitive.Track>
        {Array.from({ length: _values.length }, (_, index) => (
          <SliderPrimitive.Thumb
            data-slot="slider-thumb"
            key={index}
            index={index}
            aria-label={getThumbLabel(index)}
            className="relative block size-4 shrink-0 rounded-full border-2 border-primary bg-background shadow-xs ring-ring/50 transition-[color,box-shadow] select-none after:absolute after:-inset-2.5 hover:ring-3 focus-visible:ring-3 focus-visible:outline-hidden active:ring-3 disabled:pointer-events-none disabled:opacity-50 cursor-grab active:cursor-grabbing"
          />
        ))}
      </SliderPrimitive.Control>
    </SliderPrimitive.Root>
  )
}

export { Slider, type SliderProps }
