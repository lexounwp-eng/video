import type { FC } from "react";
import { Composition } from "remotion";
import { StarterComposition } from "./StarterComposition";
import {
  ReferenceTimeline,
  type ReferenceTimelineProps,
} from "./ReferenceTimeline";

export const RemotionRoot: FC = () => (
  <>
    <Composition
      id="Starter"
      component={StarterComposition}
      durationInFrames={250}
      fps={50}
      width={1920}
      height={1080}
    />
    <Composition<ReferenceTimelineProps>
      id="ReferenceTimeline"
      component={ReferenceTimeline}
      defaultProps={{
        sourcePath: "",
        fps: 50,
        width: 1920,
        height: 1080,
        durationInFrames: 250,
        clips: [],
      }}
      durationInFrames={250}
      fps={50}
      width={1920}
      height={1080}
      calculateMetadata={({ props }) => ({
        durationInFrames: props.durationInFrames,
        fps: props.fps,
        width: props.width,
        height: props.height,
      })}
    />
  </>
);
