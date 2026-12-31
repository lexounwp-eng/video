import type { FC } from "react";
import {
  AbsoluteFill,
  OffthreadVideo,
  Sequence,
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

export const ReferenceTimeline: FC<ReferenceTimelineProps> = ({
  sourcePath,
  clips,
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
            style={{ width: "100%", height: "100%", objectFit: "contain" }}
          />
        </AbsoluteFill>
      </Sequence>
    ))}
  </AbsoluteFill>
);
