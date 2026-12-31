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
          <div
            style={{
              position: "absolute",
              top: 34,
              left: 40,
              padding: "8px 14px",
              borderLeft: "3px solid #c6d0d8",
              background: "rgba(12,18,24,0.52)",
              color: "#f4f6f7",
              fontFamily: "Arial, sans-serif",
              fontSize: 20,
              letterSpacing: 2,
            }}
          >
            <div>SCENE {String(clip.id).padStart(2, "0")}</div>
            {clip.referenceScene != null ? (
              <div style={{ marginTop: 4, fontSize: 14, letterSpacing: 1 }}>
                REF {String(clip.referenceScene).padStart(2, "0")}
                {typeof clip.referenceSimilarity === "number"
                  ? ` · ${Math.round(clip.referenceSimilarity * 100)}% visual match`
                  : ""}
              </div>
            ) : null}
            {clip.pacingCategory ? (
              <div style={{ marginTop: 4, fontSize: 13, letterSpacing: 0 }}>
                {clip.pacingCategory.replaceAll("_", " ")}
              </div>
            ) : null}
            {typeof clip.referenceShotDurationMedianSeconds === "number" ? (
              <div style={{ marginTop: 4, fontSize: 12, letterSpacing: 0 }}>
                REF PACE · median {clip.referenceShotDurationMedianSeconds.toFixed(1)}s
                {typeof clip.referenceShotDurationQ1Seconds === "number" &&
                typeof clip.referenceShotDurationQ3Seconds === "number"
                  ? ` · range ${clip.referenceShotDurationQ1Seconds.toFixed(1)}–${clip.referenceShotDurationQ3Seconds.toFixed(1)}s`
                  : ""}
              </div>
            ) : null}
            {clip.reviewPriorityLevel ? (
              <div style={{ marginTop: 5, fontSize: 13, letterSpacing: 0 }}>
                REVIEW PRIORITY · {clip.reviewPriorityLevel.toUpperCase()}
                {typeof clip.reviewPriorityScore === "number"
                  ? ` · ${clip.reviewPriorityScore.toFixed(0)}/100`
                  : ""}
              </div>
            ) : null}
            {clip.reviewPriorityReasons && clip.reviewPriorityReasons.length > 0 ? (
              <div style={{ marginTop: 3, fontSize: 11, letterSpacing: 0, maxWidth: 720 }}>
                {clip.reviewPriorityReasons.join(" · ").replaceAll("_", " ")}
              </div>
            ) : null}
            {clip.reviewCues && clip.reviewCues.length > 0 ? (
              <div style={{ marginTop: 4, fontSize: 12, letterSpacing: 0 }}>
                REVIEW CUES · {clip.reviewCues.length} timing point(s) · no automatic trims
              </div>
            ) : null}
          </div>
        </AbsoluteFill>
      </Sequence>
    ))}
  </AbsoluteFill>
);
