/* Atelier de la Colline — Interactions multi-pages */
(function () {
    'use strict';

    let currentProjectId = null;
    let currentProjectNbImages = 0;
    let currentLightboxIndex = 0;

    let allTeamMembers = [];
    let currentTeamIndex = 0;

    let sortDirection = 1;
    let currentSortColumn = 'id';

    let savedScrollPosition = 0;
    let vignettesScrollTimer = null;
    let mainCarouselScrollTimer = null;
    let resizeCarouselTimer = null;

    function getRoot() {
        return document.body.getAttribute('data-root') || '';
    }

    function lockScroll() {
        savedScrollPosition = window.scrollY;
        document.body.style.position = 'fixed';
        document.body.style.top = `-${savedScrollPosition}px`;
        document.body.style.width = '100%';
    }

    function unlockScroll() {
        document.body.style.position = '';
        document.body.style.top = '';
        document.body.style.width = '';
        window.scrollTo(0, savedScrollPosition);
    }

    /* ==================== COUVERTURE PLEIN ÉCRAN SCROLLABLE (OPTION 2) ==================== */
    function initHeroCover() {
        const heroCover = document.getElementById('hero-cover');
        const heroBg = document.getElementById('hero-bg');
        if (!heroCover || !heroBg) return;

        const nbCouv = parseInt(heroCover.getAttribute('data-nb-couv') || '1', 10);
        if (nbCouv > 1) {
            const rand = Math.floor(Math.random() * nbCouv) + 1;
            if (rand !== 1) {
                heroBg.classList.remove('loaded');
                heroBg.dataset.tried = '';
                heroBg.src = `${getRoot()}Images/Couverture/${rand}.webp`;
            }
        }
    }

    window.scrollToProjects = function (event) {
        const target = document.getElementById('projets');
        if (!target) return true;
        if (event) event.preventDefault();
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
        return false;
    };

    window.scrollToHero = function (event) {
        const heroCover = document.getElementById('hero-cover');
        if (!heroCover) return true;
        if (event) event.preventDefault();
        window.scrollTo({ top: 0, behavior: 'smooth' });
        return false;
    };

    /* ==================== FILTRES BESOIN CLIENT (ACCUEIL) ==================== */
    window.filterProjects = function (categorySlug, btnElement) {
        const grid = document.getElementById('projects-grid');
        if (!grid) return;

        document.querySelectorAll('.filter-btn').forEach(btn => {
            const isTarget = btnElement ? (btn === btnElement) : (btn.getAttribute('data-filter') === categorySlug);
            btn.classList.toggle('active-sort', isTarget);
            btn.setAttribute('aria-pressed', isTarget ? 'true' : 'false');
        });

        const cards = Array.from(grid.querySelectorAll('.project-card'));
        cards.forEach(card => {
            const rawCats = (card.getAttribute('data-categories') || '').split(/\s+/).filter(Boolean);
            const matches = (categorySlug === 'all') || rawCats.includes(categorySlug);
            if (matches) {
                const wasHidden = card.classList.contains('is-hidden');
                card.classList.remove('is-hidden');
                if (wasHidden) {
                    card.style.animation = 'none';
                    void card.offsetWidth;
                    card.style.animation = 'fadeIn 0.35s ease-out';
                }
            } else {
                card.classList.add('is-hidden');
            }
        });
    };

    /* ==================== TRI DES PROJETS (ACCUEIL) ==================== */
    window.sortTable = function (column, btnElement) {
        const grid = document.getElementById('projects-grid');
        if (!grid) return;

        document.querySelectorAll('.sort-btn').forEach(b => b.classList.remove('active-sort'));
        if (btnElement) btnElement.classList.add('active-sort');

        if (currentSortColumn === column) {
            sortDirection *= -1;
        } else {
            sortDirection = 1;
            currentSortColumn = column;
        }

        const cards = Array.from(grid.querySelectorAll('.project-card'));
        cards.sort((a, b) => {
            let valA = a.getAttribute('data-' + column) || '';
            let valB = b.getAttribute('data-' + column) || '';
            const numA = parseFloat(valA);
            const numB = parseFloat(valB);
            if (!isNaN(numA) && !isNaN(numB) && valA.trim() !== '' && valB.trim() !== '') {
                return (numA - numB) * sortDirection;
            }
            valA = valA.toLowerCase();
            valB = valB.toLowerCase();
            if (valA < valB) return -1 * sortDirection;
            if (valA > valB) return 1 * sortDirection;
            return 0;
        });

        cards.forEach(card => grid.appendChild(card));
    };

    window.reverseSort = function (btnElement) {
        const grid = document.getElementById('projects-grid');
        if (!grid) return;

        document.querySelectorAll('.sort-btn').forEach(b => b.classList.remove('active-sort'));
        if (btnElement) btnElement.classList.add('active-sort');

        sortDirection *= -1;
        const cards = Array.from(grid.querySelectorAll('.project-card')).reverse();
        cards.forEach(card => grid.appendChild(card));
    };

    /* ==================== CARROUSELS PROJET & VIGNETTES ==================== */
    function silentResetScroll(track, targetLeft) {
        track.style.scrollBehavior = 'auto';
        track.style.scrollSnapType = 'none';
        track.scrollLeft = targetLeft;
        void track.offsetWidth;
        track.style.scrollSnapType = '';
        track.style.scrollBehavior = '';
    }

    function initMobileMainCarousel() {
        const track = document.querySelector('.project .carousel-track');
        if (!track || window.innerWidth > 1300 || track.dataset.infinite !== 'true') return;
        const setWidth = track.scrollWidth / 3;
        if (setWidth > 0) silentResetScroll(track, setWidth);
    }

    function handleMainCarouselInfiniteScroll() {
        const track = document.querySelector('.project .carousel-track');
        if (!track || window.innerWidth > 1300 || track.dataset.infinite !== 'true') return;

        clearTimeout(mainCarouselScrollTimer);
        mainCarouselScrollTimer = setTimeout(() => {
            const setWidth = track.scrollWidth / 3;
            const slideW = track.clientWidth;
            if (setWidth <= 0 || slideW <= 0) return;

            if (track.scrollLeft >= setWidth * 2 - slideW * 0.5) {
                silentResetScroll(track, track.scrollLeft - setWidth);
            } else if (track.scrollLeft < setWidth - slideW * 0.5) {
                silentResetScroll(track, track.scrollLeft + setWidth);
            }
        }, 120);
    }

    window.moveCarousel = function (clickedZone, dir) {
        const outer = clickedZone.closest('.carousel-outer');
        const vp = outer ? outer.querySelector('.carousel-viewport') : clickedZone.closest('.carousel-viewport');
        if (!vp) return;
        const track = vp.querySelector('.carousel-track');
        if (!track || track.children.length <= 1) return;

        if (window.innerWidth <= 1300) {
            const slideW = track.clientWidth;
            if (track.dataset.infinite === 'true') {
                const setWidth = track.scrollWidth / 3;
                if (dir === 1 && track.scrollLeft >= setWidth * 2 - slideW * 1.1) {
                    silentResetScroll(track, track.scrollLeft - setWidth);
                } else if (dir === -1 && track.scrollLeft <= slideW * 1.1) {
                    silentResetScroll(track, track.scrollLeft + setWidth);
                }
            }
            track.scrollBy({ left: dir * slideW, behavior: 'smooth' });
            return;
        }

        if (vp.getAttribute('data-is-animating') === 'true') return;
        vp.setAttribute('data-is-animating', 'true');

        if (dir === 1) {
            track.style.transition = 'transform 0.4s cubic-bezier(0.25, 1, 0.5, 1)';
            track.style.transform = 'translateX(-100%)';
            setTimeout(() => {
                track.style.transition = 'none';
                track.appendChild(track.firstElementChild);
                track.style.transform = 'translateX(0)';
                vp.setAttribute('data-is-animating', 'false');
            }, 400);
        } else {
            track.style.transition = 'none';
            track.insertBefore(track.lastElementChild, track.firstElementChild);
            track.style.transform = 'translateX(-100%)';
            void track.offsetWidth;
            track.style.transition = 'transform 0.4s cubic-bezier(0.25, 1, 0.5, 1)';
            track.style.transform = 'translateX(0)';
            setTimeout(() => { vp.setAttribute('data-is-animating', 'false'); }, 400);
        }
    };

    function initMobileVignettesScroll() {
        const track = document.getElementById('vignettes-track');
        if (!track || window.innerWidth > 1300 || track.dataset.infinite !== 'true') return;
        const setWidth = track.scrollWidth / 3;
        if (setWidth > 0) silentResetScroll(track, setWidth);
    }

    function handleVignettesInfiniteScroll() {
        const track = document.getElementById('vignettes-track');
        if (!track || window.innerWidth > 1300 || track.dataset.infinite !== 'true') return;

        clearTimeout(vignettesScrollTimer);
        vignettesScrollTimer = setTimeout(() => {
            const setWidth = track.scrollWidth / 3;
            const slideW = track.firstElementChild ? track.firstElementChild.getBoundingClientRect().width : track.clientWidth / 3;
            if (setWidth <= 0 || slideW <= 0) return;

            if (track.scrollLeft >= setWidth * 2 - slideW * 0.5) {
                silentResetScroll(track, track.scrollLeft - setWidth);
            } else if (track.scrollLeft < setWidth - slideW * 0.5) {
                silentResetScroll(track, track.scrollLeft + setWidth);
            }
        }, 120);
    }

    window.moveVignettes = function (dir) {
        const vp = document.querySelector('.vignettes-viewport');
        const track = document.getElementById('vignettes-track');
        if (!vp || !track || track.children.length <= 1) return;

        if (window.innerWidth <= 1300) {
            const slideW = track.firstElementChild ? track.firstElementChild.getBoundingClientRect().width : track.clientWidth / 3;
            if (track.dataset.infinite === 'true') {
                const setWidth = track.scrollWidth / 3;
                if (dir === 1 && track.scrollLeft >= setWidth * 2 - track.clientWidth) {
                    silentResetScroll(track, track.scrollLeft - setWidth);
                } else if (dir === -1 && track.scrollLeft <= slideW * 1.1) {
                    silentResetScroll(track, track.scrollLeft + setWidth);
                }
            }
            track.scrollBy({ left: dir * track.clientWidth, behavior: 'smooth' });
            return;
        }

        if (vp.getAttribute('data-is-animating') === 'true' || track.children.length <= 3) return;
        vp.setAttribute('data-is-animating', 'true');

        if (dir === 1) {
            track.style.transition = 'transform 0.6s ease-in-out';
            track.style.transform = 'translateX(-100%)';
            setTimeout(() => {
                track.style.transition = 'none';
                for (let i = 0; i < 3; i++) track.appendChild(track.firstElementChild);
                track.style.transform = 'translateX(0)';
                vp.setAttribute('data-is-animating', 'false');
            }, 600);
        } else {
            track.style.transition = 'none';
            for (let i = 0; i < 3; i++) track.insertBefore(track.lastElementChild, track.firstElementChild);
            track.style.transform = 'translateX(-100%)';
            void track.offsetWidth;
            track.style.transition = 'transform 0.6s ease-in-out';
            track.style.transform = 'translateX(0)';
            setTimeout(() => { vp.setAttribute('data-is-animating', 'false'); }, 600);
        }
    };

    /* ==================== LIGHTBOX PROJET ==================== */
    function updateLightboxImage() {
        const lbImg = document.getElementById('lightbox-img');
        if (!lbImg || !currentProjectId) return;
        lbImg.classList.remove('loaded');
        lbImg.dataset.tried = '';
        lbImg.src = `${getRoot()}Images/Projet/Projet ${currentProjectId}/${currentLightboxIndex}.webp`;
    }

    window.openLightbox = function (index) {
        const lightbox = document.getElementById('lightbox');
        if (!lightbox || !currentProjectId) return;
        currentLightboxIndex = index;
        updateLightboxImage();
        lightbox.classList.add('active');
        lightbox.setAttribute('aria-hidden', 'false');

        lightbox.querySelectorAll('.close-btn, .click-zone, [role="button"]').forEach(btn => btn.setAttribute('tabindex', '0'));
        const closeBtn = lightbox.querySelector('.close-btn');
        if (closeBtn) closeBtn.focus();
        lockScroll();
    };

    window.closeLightbox = function () {
        const lightbox = document.getElementById('lightbox');
        if (!lightbox) return;
        lightbox.classList.remove('active');
        lightbox.setAttribute('aria-hidden', 'true');

        lightbox.querySelectorAll('.close-btn, .click-zone, [role="button"]').forEach(btn => btn.setAttribute('tabindex', '-1'));
        unlockScroll();
    };

    window.moveLightbox = function (dir) {
        if (!currentProjectNbImages) return;
        currentLightboxIndex += dir;
        if (currentLightboxIndex < 0) currentLightboxIndex = currentProjectNbImages - 1;
        if (currentLightboxIndex >= currentProjectNbImages) currentLightboxIndex = 0;
        updateLightboxImage();
    };

    /* ==================== LIGHTBOX ÉQUIPE ==================== */
    function updateTeamLightbox() {
        const member = allTeamMembers[currentTeamIndex];
        const card = document.getElementById('team-lightbox-card');
        if (!member || !card) return;

        card.innerHTML = `
            <div style="display: flex; align-items: center; justify-content: space-between; width: 100%; margin-bottom: 25px;">
                <div class="click-zone-inline" role="button" tabindex="0" aria-label="Profil précédent" onclick="moveTeamLightbox(-1); event.stopPropagation();" onkeydown="if(event.key === 'Enter') { moveTeamLightbox(-1); event.stopPropagation(); }">
                    <div class="arrow-icon icon-left" style="background-color: #ffffff;"></div>
                </div>
                <div class="portrait-placeholder" style="width: 100%; max-width: 300px; aspect-ratio: 1 / 1; background: transparent;">
                    <img src="${getRoot()}Images/Equipe/Profil_${member.index}.webp" class="blur-load" onload="this.classList.add('loaded')" alt="Portrait de ${member.name}" style="object-fit: cover; width: 100%; height: 100%;" width="800" height="800" onerror="if(!this.dataset.tried){this.dataset.tried='1';this.src=this.src.replace('.webp', '.jpg');}else{this.onerror=null; this.style.display='none'; this.parentNode.innerHTML='PHOTO ${member.index}';}">
                </div>
                <div class="click-zone-inline" role="button" tabindex="0" aria-label="Profil suivant" onclick="moveTeamLightbox(1); event.stopPropagation();" onkeydown="if(event.key === 'Enter') { moveTeamLightbox(1); event.stopPropagation(); }">
                    <div class="arrow-icon icon-right" style="background-color: #ffffff;"></div>
                </div>
            </div>
            <div class="member-name">${member.name}</div>
            <div class="member-cv">${member.bioHtml}</div>
        `;
        card.scrollTop = 0;
    }

    window.openTeamLightbox = function (index) {
        const lightbox = document.getElementById('team-lightbox');
        if (!lightbox || !allTeamMembers.length) return;
        currentTeamIndex = index;
        updateTeamLightbox();
        lightbox.classList.add('active');
        lightbox.setAttribute('aria-hidden', 'false');

        lightbox.querySelectorAll('.close-btn, .click-zone-inline, [role="button"]').forEach(btn => btn.setAttribute('tabindex', '0'));
        const closeBtn = lightbox.querySelector('.close-btn');
        if (closeBtn) closeBtn.focus();
        lockScroll();
    };

    window.closeTeamLightbox = function () {
        const lightbox = document.getElementById('team-lightbox');
        if (!lightbox) return;
        lightbox.classList.remove('active');
        lightbox.setAttribute('aria-hidden', 'true');

        lightbox.querySelectorAll('.close-btn, .click-zone-inline, [role="button"]').forEach(btn => btn.setAttribute('tabindex', '-1'));
        unlockScroll();
    };

    window.moveTeamLightbox = function (dir) {
        if (!allTeamMembers.length) return;
        currentTeamIndex += dir;
        if (currentTeamIndex < 0) currentTeamIndex = allTeamMembers.length - 1;
        if (currentTeamIndex >= allTeamMembers.length) currentTeamIndex = 0;
        updateTeamLightbox();
    };

    /* ==================== ACCORDÉONS EXPANDABLES MOBILE ==================== */
    window.toggleSection = function (btn) {
        const wrapper = btn.closest('.expandable-wrapper');
        const content = wrapper.querySelector('.expandable-content');
        if (!wrapper || !content) return;

        if (!wrapper.classList.contains('expanded')) {
            content.style.maxHeight = content.scrollHeight + 'px';
            wrapper.classList.add('expanded');
        } else {
            content.style.maxHeight = content.scrollHeight + 'px';
            void content.offsetWidth;
            content.style.maxHeight = '';
            wrapper.classList.remove('expanded');

            const rect = wrapper.getBoundingClientRect();
            if (rect.top < 0) {
                window.scrollBy({ top: rect.top - 80, behavior: 'smooth' });
            }
        }
    };

    /* ==================== CLAVIER & SWIPE LIGHTBOX ==================== */
    let touchStartX = 0;
    let touchStartY = 0;

    document.addEventListener('touchstart', e => {
        touchStartX = e.changedTouches[0].screenX;
        touchStartY = e.changedTouches[0].screenY;
    }, { passive: true });

    document.addEventListener('touchend', e => {
        const diffX = e.changedTouches[0].screenX - touchStartX;
        const diffY = e.changedTouches[0].screenY - touchStartY;

        if (Math.abs(diffX) > Math.abs(diffY) && Math.abs(diffX) > 40) {
            const lightbox = document.getElementById('lightbox');
            if (lightbox && lightbox.classList.contains('active')) {
                window.moveLightbox(diffX < 0 ? 1 : -1);
                return;
            }
            const teamLightbox = document.getElementById('team-lightbox');
            if (teamLightbox && teamLightbox.classList.contains('active')) {
                window.moveTeamLightbox(diffX < 0 ? 1 : -1);
            }
        }
    }, { passive: true });

    document.addEventListener('keydown', e => {
        const lightbox = document.getElementById('lightbox');
        const teamLightbox = document.getElementById('team-lightbox');
        if (lightbox && lightbox.classList.contains('active')) {
            if (e.key === 'Escape') window.closeLightbox();
            if (e.key === 'ArrowRight') window.moveLightbox(1);
            if (e.key === 'ArrowLeft') window.moveLightbox(-1);
        } else if (teamLightbox && teamLightbox.classList.contains('active')) {
            if (e.key === 'Escape') window.closeTeamLightbox();
            if (e.key === 'ArrowRight') window.moveTeamLightbox(1);
            if (e.key === 'ArrowLeft') window.moveTeamLightbox(-1);
        }
    });

    /* ==================== INITIALISATION DOM ==================== */
    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('img.blur-load').forEach(img => {
            if (img.complete && img.naturalWidth > 0) {
                img.classList.add('loaded');
            }
        });

        document.querySelectorAll('#lightbox, #team-lightbox').forEach(lb => {
            lb.querySelectorAll('.close-btn, .click-zone, .click-zone-inline, [role="button"]').forEach(btn => btn.setAttribute('tabindex', '-1'));
        });

        initHeroCover();

        const params = new URLSearchParams(window.location.search);
        const initialFilter = params.get('filtre');
        if (initialFilter && document.querySelector(`.filter-btn[data-filter="${initialFilter}"]`)) {
            window.filterProjects(initialFilter);
            const projTarget = document.getElementById('projets');
            if (projTarget) projTarget.scrollIntoView({ behavior: 'auto', block: 'start' });
        }

        const projArticle = document.querySelector('article.project[data-project-id]');
        if (projArticle) {
            currentProjectId = projArticle.getAttribute('data-project-id');
            currentProjectNbImages = parseInt(projArticle.getAttribute('data-nb-images') || '1', 10);

            const mainTrack = projArticle.querySelector('.carousel-track');
            if (mainTrack) mainTrack.addEventListener('scroll', handleMainCarouselInfiniteScroll, { passive: true });

            const vTrack = document.getElementById('vignettes-track');
            if (vTrack) vTrack.addEventListener('scroll', handleVignettesInfiniteScroll, { passive: true });

            requestAnimationFrame(() => {
                initMobileMainCarousel();
                initMobileVignettesScroll();
            });
        }

        const teamDataEl = document.getElementById('team-data');
        if (teamDataEl) {
            try {
                allTeamMembers = JSON.parse(teamDataEl.textContent || '[]');
            } catch (e) {
                allTeamMembers = [];
            }
        }
    });

    window.addEventListener('resize', () => {
        clearTimeout(resizeCarouselTimer);
        resizeCarouselTimer = setTimeout(() => {
            initMobileMainCarousel();
            initMobileVignettesScroll();
        }, 150);
    });
})();
