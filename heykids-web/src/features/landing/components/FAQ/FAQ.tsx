import { useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { faqs } from '../../data';
import styles from './FAQ.module.scss';

export function FAQ() {
  const [openIndex, setOpenIndex] = useState<number | null>(0);

  return (
    <section id="preguntas" className={styles.section}>
      <div className={styles.container}>
        <div className={styles.heading}>
          <h2>Preguntas Frecuentes</h2>
          <p>Todo lo que necesitás saber sobre la seguridad y privacidad de nuestra plataforma.</p>
        </div>
        <div className={styles.list}>
          {faqs.map((faq, index) => {
            const isOpen = openIndex === index;
            return (
              <div className={styles.item} key={faq.q}>
                <button
                  className={styles.question}
                  onClick={() => setOpenIndex(isOpen ? null : index)}
                  aria-expanded={isOpen}
                >
                  <span>{faq.q}</span>
                  <ChevronDown size={16} className={isOpen ? styles.chevronOpen : styles.chevron} />
                </button>
                {isOpen && <div className={styles.answer}>{faq.a}</div>}
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
