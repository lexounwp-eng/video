import type { FC } from "react";
import "./fonts.css";
import {
  AbsoluteFill,
  OffthreadVideo,
  Sequence,
  interpolate,
  useCurrentFrame,
} from "remotion";

export type RemotionTimelineClip = {
  id: number;
  sequenceInFrame: number;
  durationInFrames: number;
  sourceInFrame: number;
  sourceOutFrame: number;
  sourceInSeconds: number;
  sourceOutSeconds: number;
  transcriptText: string;
  colorAdjustment?: {
    brightness: number;
    saturation: number;
    warmthDelta: number;
    visualSimilarity: number;
    requiresHumanReview: boolean;
  };
  referenceTextStyle?: {
    startSeconds: number;
    endSeconds: number;
    x: number;
    y: number;
    widthRatio: number;
    heightRatio: number;
    motion: "moves_up" | "moves_down" | "mostly_static";
    confidence: number;
    samples: number;
    requiresHumanReview: boolean;
  };
  captions?: {
    startFrame: number;
    durationInFrames: number;
    text: string;
    style: {
      x: number;
      y: number;
      widthRatio: number;
      heightRatio: number;
      motion: "moves_up" | "moves_down" | "mostly_static";
      textColor?: string;
      requiresHumanReview: boolean;
    };
  }[];
  referenceScene?: number | null;
  referenceSimilarity?: number | null;
  referenceTimestampSeconds?: number | null;
  pacingCategory?: string | null;
  pacingHint?: string;
  referenceShotDurationQ1Seconds?: number | null;
  referenceShotDurationMedianSeconds?: number | null;
  referenceShotDurationQ3Seconds?: number | null;
  reviewPriorityScore?: number;
  reviewPriorityLevel?: "low" | "medium" | "high";
  reviewPriorityReasons?: string[];
  reviewCues?: {
    type: string;
    startSeconds: number;
    endSeconds: number;
    durationSeconds: number;
    suggestedAction: string;
    requiresHumanReview: boolean;
  }[];
};

export type ReferenceTimelineProps = {
  sourcePath: string;
  fps: number;
  width: number;
  height: number;
  durationInFrames: number;
  clips: RemotionTimelineClip[];
  schemaVersion?: number;
  sourceDurationSeconds?: number;
  preservesAllSourceFootage?: boolean;
  automaticCutsApplied?: number;
};

type ReferenceCaptionProps = {
  text: string;
  style: NonNullable<RemotionTimelineClip["captions"]>[number]["style"];
  compositionHeight: number;
};

const ReferenceCaption: FC<ReferenceCaptionProps> = ({
  text,
  style,
  compositionHeight,
}) => {
  const frame = useCurrentFrame();
  const initialOffset = style.motion === "moves_up" ? 22 : style.motion === "moves_down" ? -22 : 0;
  const offset = initialOffset === 0
    ? 0
    : interpolate(frame, [0, 8], [initialOffset, 0], { extrapolateRight: "clamp" });
  const opacity = initialOffset === 0
    ? 1
    : interpolate(frame, [0, 8], [0.35, 1], { extrapolateRight: "clamp" });
  const fontSize = Math.max(24, Math.min(82, style.heightRatio * compositionHeight * 0.78));

  return (
    <div
      dir="rtl"
      style={{
        position: "absolute",
        left: `${style.x * 100}%`,
        top: `${style.y * 100}%`,
        width: `${Math.max(0.12, Math.min(style.widthRatio, 0.96)) * 100}%`,
        maxHeight: `${Math.max(0.04, Math.min(style.heightRatio * 2.8, 0.32)) * 100}%`,
        transform: `translate(-50%, calc(-50% + ${offset}px))`,
        opacity,
        color: style.textColor ?? "#ffffff",
        fontFamily: '"DanaFaNum Bold", "Tahoma", sans-serif',
        fontWeight: 700,
        fontSize,
        lineHeight: 1.35,
        textAlign: "center",
        whiteSpace: "pre-line",
        overflow: "hidden",
        overflowWrap: "anywhere",
        textShadow: "0 2px 8px rgba(0,0,0,0.92), 0 0 2px rgba(0,0,0,0.95)",
        pointerEvents: "none",
      }}
    >
      {text}
    </div>
  );
};

export const ReferenceTimeline: FC<ReferenceTimelineProps> = ({
  sourcePath,
  clips,
  height,
}) => (
  <AbsoluteFill style={{ backgroundColor: "#111820" }}>
    {clips.map((clip) => (
      <Sequence
        key={clip.id}
        from={clip.sequenceInFrame}
        durationInFrames={clip.durationInFrames}
        name={`Scene ${String(clip.id).padStart(2, "0")}`}
      >
        <AbsoluteFill>
          <OffthreadVideo
            src={sourcePath}
            startFrom={clip.sourceInFrame}
            endAt={clip.sourceOutFrame}
            style={{
              width: "100%",
              height: "100%",
              objectFit: "contain",
              filter: clip.colorAdjustment
                ? `brightness(${clip.colorAdjustment.brightness}) saturate(${clip.colorAdjustment.saturation})`
                : undefined,
            }}
          />
          {clip.captions?.map((caption, captionIndex) => (
            <Sequence
              key={`${clip.id}-caption-${captionIndex}`}
              from={caption.startFrame}
              durationInFrames={caption.durationInFrames}
              name={`Caption ${captionIndex + 1}`}
            >
              <ReferenceCaption
                text={caption.text}
                style={caption.style}
                compositionHeight={height}
              />
            </Sequence>
          ))}
          {clip.colorAdjustment && Math.abs(clip.colorAdjustment.warmthDelta) >= 0.015 ? (
            <AbsoluteFill
              style={{
                pointerEvents: "none",
                backgroundColor: clip.colorAdjustment.warmthDelta > 0
                  ? `rgba(255, 166, 90, ${Math.min(Math.abs(clip.colorAdjustment.warmthDelta) * 0.5, 0.12)})`
                  : `rgba(90, 145, 255, ${Math.min(Math.abs(clip.colorAdjustment.warmthDelta) * 0.5, 0.12)})`,
                mixBlendMode: "soft-light",
              }}
            />
          ) : null}
        </AbsoluteFill>
      </Sequence>
    ))}
  </AbsoluteFill>
);
