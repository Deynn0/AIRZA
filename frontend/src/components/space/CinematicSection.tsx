import React, { useEffect, useRef } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';

gsap.registerPlugin(ScrollTrigger);

interface CinematicSectionProps {
  id: string;
  children: React.ReactNode;
  className?: string;
  /** Subtle ambient glow tint on the transition backdrop */
  accent?: 'cyan' | 'blue' | 'emerald' | 'none';
  /** If true, this is the final section and does not fade out as you pass it */
  isLast?: boolean;
}

/**
 * Full-screen cinematic section wrapper powered by a single coordinated
 * GSAP ScrollTrigger timeline. Produces an overlapping reveal-and-recede
 * transition between consecutive sections — reversing cleanly on scroll up.
 */
export const CinematicSection: React.FC<CinematicSectionProps> = ({
  id,
  children,
  className = '',
  accent = 'blue',
  isLast = false,
}) => {
  const sectionRef = useRef<HTMLElement | null>(null);
  const surfaceRef = useRef<HTMLDivElement | null>(null);
  const innerRef = useRef<HTMLDivElement | null>(null);
  const veilRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const section = sectionRef.current;
    const surface = surfaceRef.current;
    const inner = innerRef.current;
    const veil = veilRef.current;
    if (!section || !surface || !inner) return undefined;

    const mm = gsap.matchMedia();

    mm.add('(prefers-reduced-motion: no-preference)', () => {
      const ctx = gsap.context(() => {
        // Coordinated entrance timeline: section slides gently forward & reveals
        const enterTl = gsap.timeline({
          scrollTrigger: {
            trigger: section,
            start: 'top 92%',
            end: 'top 22%',
            scrub: 0.65,
            invalidateOnRefresh: true,
          },
        });

        enterTl
          .fromTo(
            surface,
            {
              opacity: 0.15,
              y: 52,
              scale: 0.965,
            },
            {
              opacity: 1,
              y: 0,
              scale: 1,
              ease: 'power2.out',
              duration: 1,
            },
            0
          )
          .fromTo(
            inner.querySelectorAll('.cinematic-stagger'),
            {
              opacity: 0,
              y: 26,
            },
            {
              opacity: 1,
              y: 0,
              stagger: 0.08,
              ease: 'power2.out',
              duration: 0.85,
            },
            0.12
          );

        // Coordinated recede timeline: current section softly recedes as the next overlaps it
        if (!isLast) {
          const exitTl = gsap.timeline({
            scrollTrigger: {
              trigger: section,
              start: 'bottom 88%',
              end: 'bottom 12%',
              scrub: 0.65,
              invalidateOnRefresh: true,
            },
          });

          exitTl.to(
            surface,
            {
              scale: 0.95,
              y: -28,
              opacity: 0.42,
              ease: 'power1.inOut',
              duration: 1,
            },
            0
          );

          if (veil) {
            exitTl.to(
              veil,
              {
                opacity: 0.62,
                ease: 'power1.inOut',
                duration: 1,
              },
              0
            );
          }
        }
      }, section);

      return () => ctx.revert();
    });

    return () => mm.revert();
  }, [isLast]);

  return (
    <section
      id={id}
      ref={sectionRef}
      className={`space-section cinematic-section cinematic-section--${accent} ${className}`}
    >
      <div ref={veilRef} className="cinematic-section__veil" aria-hidden="true" />
      <div ref={surfaceRef} className="cinematic-section__surface">
        <div ref={innerRef} className="space-container">
          {children}
        </div>
      </div>
    </section>
  );
};
